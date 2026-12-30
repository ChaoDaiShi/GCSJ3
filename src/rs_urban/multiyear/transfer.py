"""多期扩展：用已有年份模型迁移分类新年份影像。

限制说明：新年份没有独立标注样本，迁移分类只用于时序轨迹与专题分析的相对变化，
不作为独立精度验证；输出报告显式记录来源模型与"未独立验证"标记。
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import joblib
import numpy as np
import rasterio

from rs_urban.classify import build_colormap, predict_raster_windowed
from rs_urban.contracts import ProjectContext
from rs_urban.evaluate import sieve_classification


def prepare_year_inputs(ctx: ProjectContext, year: int) -> tuple[Path, Path]:
    """把 processed/features/feat_<year>_30m.tif 发布为标准输入，并生成有效掩膜。"""
    # 1. 找到预处理阶段生成的 19 维特征栈，复制到该年份的标准工作目录
    feat = ctx.data / "processed" / "features" / f"feat_{year}_30m.tif"
    if not feat.exists():
        raise FileNotFoundError(f"Feature stack not found: {feat}")
    dst_dir = ctx.data / "processed" / str(year)
    dst_dir.mkdir(parents=True, exist_ok=True)
    dst_feat = dst_dir / "features_30m.tif"
    shutil.copy2(feat, dst_feat)

    # 2. 逐像元检查全部波段：只要任一波段为 NaN/Inf 或 -9999，就标记为无效（0），全部有效才标 1
    float_nodata = float(ctx.config.get("float_nodata", -9999.0))
    with rasterio.open(dst_feat) as src:
        arr = src.read().astype("float32")
        valid = np.all(np.isfinite(arr) & (arr != float_nodata), axis=0).astype("uint8")
        profile = src.profile.copy()
        profile.update(count=1, dtype="uint8", nodata=255)
        valid_path = dst_dir / "valid_features_30m.tif"
        with rasterio.open(valid_path, "w", **profile) as dst:
            dst.write(valid, 1)
    return dst_feat, valid_path


def transfer_predict(ctx: ProjectContext, source_model_year: int, target_year: int) -> Path:
    """加载 source_model_year 的随机森林模型，对 target_year 特征堆栈做全景推理。"""
    # 加载相邻年份（如 1992 或 2021）已训练好的 300 棵树随机森林模型包
    model_path = ctx.outputs / "models" / str(source_model_year) / "rf.joblib"
    if not model_path.exists():
        raise FileNotFoundError(f"Source model not found: {model_path}")
    model = joblib.load(model_path)

    # 准备目标年份的特征与有效掩膜，调用滑窗分块预测（避免整图一次性进内存）
    feats, valid = prepare_year_inputs(ctx, target_year)
    raw_path = ctx.outputs / "rasters" / f"lulc_{target_year}_raw_30m.tif"
    predict_raster_windowed(
        features_path=feats,
        valid_features_path=valid,
        output_raw_path=raw_path,
        estimator=model["estimator"],
        feature_names=list(model["feature_names"]),
        classes_config=list(ctx.config.get("classes", [])),
        float_nodata=float(ctx.config.get("float_nodata", -9999.0)),
        class_nodata=int(ctx.config.get("class_nodata", 0)),
    )
    return raw_path


def sieve_to_final(ctx: ProjectContext, year: int) -> Path:
    """对原始分类结果做 GDAL Sieve 平滑，输出 lulc_<year>_final_30m.tif（含色表）。"""
    # 读取未平滑的原始分类图，按 configs/project.toml 里的阈值（默认 4 像元、8 邻域）去椒盐碎斑
    raw_path = ctx.outputs / "rasters" / f"lulc_{year}_raw_30m.tif"
    if not raw_path.exists():
        raise FileNotFoundError(f"Raw classification not found: {raw_path}")
    post_cfg = ctx.config.get("postprocess", {}) or {}
    thresh = int(post_cfg.get("sieve_threshold_pixels", 4))
    conn = int(post_cfg.get("sieve_connectivity", 8))
    class_nodata = int(ctx.config.get("class_nodata", 0))

    with rasterio.open(raw_path) as src:
        raw = src.read(1)
        profile = src.profile.copy()

    # 小于 4 个像元（约 0.36 公顷）的孤立碎斑并入周围最大邻域类别
    final = sieve_classification(raw, threshold_pixels=thresh, connectivity=conn, nodata_val=class_nodata)
    profile.update(
        count=1, dtype="uint8", nodata=class_nodata, compress="deflate",
        tiled=True, blockxsize=256, blockysize=256,
    )
    final_path = ctx.outputs / "rasters" / f"lulc_{year}_final_30m.tif"
    with rasterio.open(final_path, "w", **profile) as dst:
        dst.write(final, 1)
        # 写入四类统一配色表（城镇橙红、耕地明黄、林草翠绿、水体蓝），QGIS 打开即见标准配色
        dst.write_colormap(
            1, build_colormap(classes_config=list(ctx.config.get("classes", [])), nodata_code=class_nodata)
        )
    return final_path


def run_transfer(ctx: ProjectContext, source_model_year: int, target_year: int) -> dict:
    """串联迁移预测、Sieve 去噪与面积统计，并显式标注「未独立验证」口径。"""
    raw = transfer_predict(ctx, source_model_year, target_year)
    final = sieve_to_final(ctx, target_year)

    with rasterio.open(final) as src:
        arr = src.read(1)

    # 按 30 m × 30 m = 900 m² 换算四类地物面积（单位：km²）
    classes = list(ctx.config.get("classes", []))
    counts = {int(c["code"]): int((arr == int(c["code"])).sum()) for c in classes}
    areas_km2 = {code: count * 900.0 / 1e6 for code, count in counts.items()}

    # 报告里把 provenance='transfer' 与 independent_validation=False 写死，防止答辩或下游误当人工精度
    report = {
        "target_year": int(target_year),
        "source_model_year": int(source_model_year),
        "provenance": "transfer",
        "independent_validation": False,
        "note": "新年份无独立标注样本；模型来自 source_model_year，仅用于时序相对变化分析。",
        "raw_raster": str(raw.relative_to(ctx.root)),
        "final_raster": str(final.relative_to(ctx.root)),
        "class_pixel_counts": counts,
        "class_areas_km2": areas_km2,
    }
    out = ctx.reports / "accuracy" / f"transfer_{target_year}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return report