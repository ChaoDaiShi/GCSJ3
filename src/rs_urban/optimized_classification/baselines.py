"""新都区四类优化分类像元级对照模型训练与推理模块 (C05)。

依据 2026-11-10 优化分类并发开发计划 (C05 契约要求)：
1. 仅对 30m 网格运行（(1992, 30) 与 (2021, 30)）；若传入 15m 网格直接返回空字典 {}；
2. 从 samples.train_csv 读取像元级训练样本并提取对应光谱特征：
   - svm_6band: 前 6 个反射率波段 (blue..swir2)，StandardScaler -> SVC(kernel='rbf', C=10.0, gamma='scale')；
   - rf_indices: 前 13 个波段 (前6波段 + 7指数)，RandomForestClassifier(n_estimators=300, min_samples_leaf=2, max_features='sqrt', class_weight='balanced_subsample', random_state=42)；
3. 全景分块预测（仅在 valid_mask == 1 的像元预测，非有效像元赋 NoData 0），保存 Byte 栅格（NoData=0），模型 joblib 与元数据 json：
   - baselines/svm_6band.joblib, baselines/svm_6band.json, baselines/svm_6band.tif
   - baselines/rf_indices.joblib, baselines/rf_indices.json, baselines/rf_indices.tif
4. 返回 {"svm_6band": svm_tif_path, "rf_indices": rf_indices_path}。
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

# 确保 GDAL/PROJ 环境变量在 Windows 环境下就绪
if "GDAL_DATA" not in os.environ:
    _conda_gdal_data = Path(sys.executable).parent / "Library" / "share" / "gdal"
    if _conda_gdal_data.exists():
        os.environ["GDAL_DATA"] = str(_conda_gdal_data)

import joblib
import numpy as np
import pandas as pd
import rasterio
import sklearn
from rasterio.windows import Window
from sklearn.ensemble import RandomForestClassifier
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVC

from rs_urban.contracts import ProjectContext
from rs_urban.optimized_classification.contracts import (
    CLASS_ORDER,
    FEATURE_NAMES,
    FEATURE_SCHEMA_ID,
    Inputs,
    SampleFiles,
)


def _predict_raster_blocks(
    model: Any,
    feat_path: Path,
    valid_mask_path: Path,
    out_path: Path,
    band_count: int,
    block_size: int = 256,
) -> None:
    """对全景栅格执行按窗口分块推理，仅在有效像元域预测并将结果写出为单波段 Byte 栅格。

    Args:
        model (Any): 具备 predict() 接口的拟合分类器模型或管道。
        feat_path (Path): 输入多波段特征栅格路径。
        valid_mask_path (Path): 有效像元掩膜栅格路径 (1=有效)。
        out_path (Path): 预测成果 GeoTIFF 输出路径。
        band_count (int): 推理所需特征波段前缀数量 (如 6 或 13)。
        block_size (int): 空间分块瓦片宽高像素大小，默认 256。
    """
    with rasterio.open(valid_mask_path) as vm_src, rasterio.open(feat_path) as feat_src:
        h = vm_src.height
        w = vm_src.width
        profile = vm_src.profile.copy()
        profile.update(
            dtype=rasterio.uint8,
            count=1,
            nodata=0,
            driver="GTiff",
        )

        band_indices = list(range(1, band_count + 1))

        with rasterio.open(out_path, "w", **profile) as dst:
            for r_off in range(0, h, block_size):
                win_h = min(block_size, h - r_off)
                for c_off in range(0, w, block_size):
                    win_w = min(block_size, w - c_off)
                    win = Window(c_off, r_off, win_w, win_h)

                    mask_block = vm_src.read(1, window=win)
                    valid_idx = mask_block == 1
                    pred_block = np.zeros((win_h, win_w), dtype=np.uint8)

                    if np.any(valid_idx):
                        feats_block = feat_src.read(band_indices, window=win).astype(np.float32)
                        # 转换形状为 (N_valid, band_count)
                        x_block = feats_block[:, valid_idx].T
                        y_pred = model.predict(x_block)
                        pred_block[valid_idx] = y_pred.astype(np.uint8)

                    dst.write(pred_block, 1, window=win)


def train_predict_baselines(
    ctx: ProjectContext,
    inputs: Inputs,
    samples: SampleFiles,
    out_dir: Path,
    block_size: int = 256,
) -> dict[str, Path]:
    """训练两类像元级对照模型 (SVM 6波段与 RF 13波段)，并执行全景分块分类制图。

    仅支持 30m 分辨率网格 ((1992, 30) 与 (2021, 30))。若传入 15m 网格直接返回空字典 {}。

    Args:
        ctx (ProjectContext): 项目运行上下文，提供配置信息。
        inputs (Inputs): 输入栅格数据容器。
        samples (SampleFiles): 样本文件容器，含 train_pixels.csv。
        out_dir (Path): 成果输出目录 (R/K/baselines/)。
        block_size (int): 全景推理分块大小，默认 256。

    Returns:
        dict[str, Path]: 包含模型标识与对应分类成果栅格路径的字典映射。
    """
    # 1. 契约要求：仅对 30m 网格运行；若传入 15m 网格直接返回空字典 {}
    if inputs.key.resolution_m != 30:
        return {}

    out_path = Path(out_dir)
    target_dir = out_path if out_path.name == "baselines" else out_path / "baselines"
    target_dir.mkdir(parents=True, exist_ok=True)

    # 2. 读取像元训练样本
    train_df = pd.read_csv(samples.train_csv)
    rows = train_df["row"].to_numpy(dtype=int)
    cols = train_df["col"].to_numpy(dtype=int)
    y_train = train_df["class_id"].to_numpy(dtype=int)

    # 3. 按样本的行列号提取像元特征。SVM 只用六个反射率波段，RF 再加七个光谱指数。
    with rasterio.open(inputs.features) as feat_src:
        feat_13_bands = feat_src.read(list(range(1, 14))).astype(np.float32)

    # shape: (N_samples, 13)
    x_train_13 = feat_13_bands[:, rows, cols].T
    x_train_6 = x_train_13[:, :6]

    # 4. 构建并拟合 svm_6band 模型 (StandardScaler -> SVC(kernel=rbf, C=10.0, gamma=scale))
    svm_cfg = ctx.config.get("baselines", {}).get("svm_6band", {})
    c_val = float(svm_cfg.get("c", 10.0))
    kernel_val = str(svm_cfg.get("kernel", "rbf"))
    gamma_val = svm_cfg.get("gamma", "scale")
    seed = int(ctx.config.get("random_seed", 42))

    # C 决定训练误分的惩罚，gamma 决定 RBF 核的局部影响半径，缩放器从训练像元拟合。
    svm_model = Pipeline(
        [
            ("scaler", StandardScaler()),
            ("classifier", SVC(kernel=kernel_val, C=c_val, gamma=gamma_val, random_state=seed)),
        ]
    )
    # RBF 核按标准化后的光谱距离衡量相似性。C 越大，训练时对违反间隔的惩罚越重。
    svm_model.fit(x_train_6, y_train)

    # 保存 svm_6band.joblib 与 svm_6band.json
    svm_joblib_path = target_dir / "svm_6band.joblib"
    joblib.dump(svm_model, svm_joblib_path)

    svm_json_path = target_dir / "svm_6band.json"
    svm_meta = {
        "model_id": "svm_6band",
        "year": inputs.key.year,
        "resolution_m": inputs.key.resolution_m,
        "feature_schema_id": FEATURE_SCHEMA_ID,
        "feature_names": list(FEATURE_NAMES[:6]),
        "class_order": list(CLASS_ORDER),
        "sample_version": ctx.config.get("sample_version", "v1"),
        "split_id": ctx.config.get("split_id", "spatial_stratified_v1"),
        "method_revision": ctx.config.get("method_revision", "xindu_opt_v1.0"),
        "seed": seed,
        "parameters": {
            "scaler": "StandardScaler",
            "kernel": kernel_val,
            "C": c_val,
            "gamma": gamma_val,
        },
        "library_versions": {
            "sklearn": sklearn.__version__,
            "numpy": np.__version__,
            "rasterio": rasterio.__version__,
            "joblib": joblib.__version__,
        },
        "train_sample_count": int(len(y_train)),
        "train_class_counts": {str(c): int(np.count_nonzero(y_train == c)) for c in CLASS_ORDER},
    }
    with open(svm_json_path, "w", encoding="utf-8") as f:
        json.dump(svm_meta, f, indent=2, ensure_ascii=False)

    # 全景分块预测 svm_6band.tif
    svm_tif_path = target_dir / "svm_6band.tif"
    _predict_raster_blocks(
        svm_model,
        inputs.features,
        inputs.valid_mask,
        svm_tif_path,
        band_count=6,
        block_size=block_size,
    )

    # 5. 构建并拟合 rf_indices 模型
    rf_cfg = ctx.config.get("baselines", {}).get("rf_indices", {})
    n_estimators = int(rf_cfg.get("n_estimators", 300))
    min_samples_leaf = int(rf_cfg.get("min_samples_leaf", 2))
    max_features = rf_cfg.get("max_features", "sqrt")
    class_weight = rf_cfg.get("class_weight", "balanced_subsample")
    rf_seed = int(rf_cfg.get("random_state", 42))

    # n_estimators 是树数，min_samples_leaf 限制叶节点最小样本数。
    # max_features 决定每次分裂考虑的候选特征数，class_weight 调整不同类别在训练中的权重。
    rf_model = RandomForestClassifier(
        n_estimators=n_estimators,
        min_samples_leaf=min_samples_leaf,
        max_features=max_features,
        class_weight=class_weight,
        random_state=rf_seed,
    )
    # 与 SVM 同时改变了算法和输入（增加 7 个指数），二者精度差不能单独归因于算法。
    rf_model.fit(x_train_13, y_train)

    # 保存 rf_indices.joblib 与 rf_indices.json
    rf_joblib_path = target_dir / "rf_indices.joblib"
    joblib.dump(rf_model, rf_joblib_path)

    rf_json_path = target_dir / "rf_indices.json"
    rf_meta = {
        "model_id": "rf_indices",
        "year": inputs.key.year,
        "resolution_m": inputs.key.resolution_m,
        "feature_schema_id": FEATURE_SCHEMA_ID,
        "feature_names": list(FEATURE_NAMES[:13]),
        "class_order": list(CLASS_ORDER),
        "sample_version": ctx.config.get("sample_version", "v1"),
        "split_id": ctx.config.get("split_id", "spatial_stratified_v1"),
        "method_revision": ctx.config.get("method_revision", "xindu_opt_v1.0"),
        "seed": rf_seed,
        "parameters": {
            "n_estimators": n_estimators,
            "min_samples_leaf": min_samples_leaf,
            "max_features": max_features,
            "class_weight": class_weight,
            "random_state": rf_seed,
        },
        "library_versions": {
            "sklearn": sklearn.__version__,
            "numpy": np.__version__,
            "rasterio": rasterio.__version__,
            "joblib": joblib.__version__,
        },
        "train_sample_count": int(len(y_train)),
        "train_class_counts": {str(c): int(np.count_nonzero(y_train == c)) for c in CLASS_ORDER},
    }
    with open(rf_json_path, "w", encoding="utf-8") as f:
        json.dump(rf_meta, f, indent=2, ensure_ascii=False)

    # 全景分块预测 rf_indices.tif
    rf_tif_path = target_dir / "rf_indices.tif"
    _predict_raster_blocks(
        rf_model,
        inputs.features,
        inputs.valid_mask,
        rf_tif_path,
        band_count=13,
        block_size=block_size,
    )

    return {
        "svm_6band": svm_tif_path,
        "rf_indices": rf_tif_path,
    }
