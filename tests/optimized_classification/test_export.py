"""成果导出、图层与前端接口交付单元测试 (C09)。

测试覆盖范围：
1. 依据 make_case 构建完整测试用例；
2. 验证 Shapefile 压缩包成员 (.shp, .shx, .dbf, .prj, .cpg) 及属性表字段 (class_id, class_name, year, area_km2)；
3. 验证 PNG 地图覆盖图模式为 RGBA，四类配色固定，无效区完全透明；
4. 验证 accuracy.json 与 classification-index.json 的 schema 结构符合 08-backend-api.md 规范；
5. 验证 15m 缺席时图层状态为 not_available，以及局部消融图生成逻辑。
"""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

import geopandas as gpd
import numpy as np
from PIL import Image
import pytest
import rasterio
from rasterio.transform import from_origin

pytestmark = [
    pytest.mark.filterwarnings("ignore::PendingDeprecationWarning"),
    pytest.mark.filterwarnings("ignore::rasterio.errors.RasterioDeprecationWarning"),
    pytest.mark.filterwarnings("ignore::UserWarning"),
    pytest.mark.filterwarnings("ignore::RuntimeWarning"),
]

from rs_urban.contracts import ProjectContext
from rs_urban.optimized_classification.contracts import (
    CLASS_NAMES,
    CLASS_ORDER,
    GridKey,
)
from rs_urban.optimized_classification.export import (
    COLOR_MAP_RGBA,
    export_classification,
)
from tests.optimized_classification.factory import make_case


def _create_synthetic_classification_raster(
    out_path: Path,
    height: int = 48,
    width: int = 48,
    res: float = 30.0,
) -> Path:
    """创建合成的四分类带研究区掩膜的分类栅格。"""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    transform = from_origin(500000.0, 3401440.0, res, res)
    crs = "EPSG:32648"

    arr = np.zeros((height, width), dtype=np.uint8)
    # 中心区域赋予 1..4 分类值，四周边缘保留为 0 (区外背景)
    arr[4:14, 4:44] = 1
    arr[14:24, 4:44] = 2
    arr[24:34, 4:44] = 3
    arr[34:44, 4:44] = 4

    with rasterio.open(
        out_path,
        "w",
        driver="GTiff",
        height=height,
        width=width,
        count=1,
        dtype=np.uint8,
        crs=crs,
        transform=transform,
        nodata=0,
    ) as dst:
        dst.write(arr, 1)

    return out_path


def _write_dummy_evaluation_json(
    report_dir: Path,
    year: int,
    res: int,
    oa: float = 0.92,
) -> Path:
    """写入模拟的网格评价结果 evaluation.json。"""
    eval_dir = report_dir / f"{year}/{res}m" / "evaluation"
    eval_dir.mkdir(parents=True, exist_ok=True)
    json_path = eval_dir / "evaluation.json"

    data = {
        "class_order": [1, 2, 3, 4],
        "minimum_oa_exclusive": 0.75,
        "target_oa_exclusive": 0.88,
        "evaluations": [
            {
                "year": year,
                "resolution_m": res,
                "model_id": "obia_stacking",
                "holdout_id": f"dummy-holdout-{year}-{res}",
                "sample_count": 40,
                "group_count": 12,
                "oa": oa,
                "kappa": 0.88,
                "confusion_matrix": [[9, 1, 0, 0], [1, 9, 0, 0], [0, 0, 9, 1], [0, 0, 1, 9]],
                "class_metrics": [
                    {"class_id": c, "precision": 0.9, "recall": 0.9, "f1": 0.9, "support": 10}
                    for c in (1, 2, 3, 4)
                ],
                "meets_minimum": True,
                "meets_target": True,
            }
        ],
    }
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    return json_path


def test_export_classification_full_pipeline(tmp_path: Path) -> None:
    """验证 export_classification 的完整交付产物规范与 schema 对齐。"""
    ctx = make_case(tmp_path)
    run_id = "test-run-20261110-r01"

    # 1. 准备 1992 30m 与 2021 30m 两个核准网格的产物
    key_1992_30m = GridKey(1992, 30)
    key_2021_30m = GridKey(2021, 30)
    approved_keys = [key_1992_30m, key_2021_30m]

    run_output_dir = ctx.outputs / "optimized_classification" / run_id
    run_report_dir = ctx.reports / "optimized_classification" / run_id

    # 放置最终分类图
    _create_synthetic_classification_raster(
        run_output_dir / "1992/30m/final/lulc_1992_30m.tif"
    )
    _create_synthetic_classification_raster(
        run_output_dir / "2021/30m/final/lulc_2021_30m.tif"
    )

    # 放置 2021 30m 的基线对照图（用于消融实验对比图生成）
    _create_synthetic_classification_raster(
        run_output_dir / "2021/30m/baselines/svm_6band.tif"
    )
    _create_synthetic_classification_raster(
        run_output_dir / "2021/30m/baselines/rf_indices.tif"
    )

    # 放置两期评价 JSON
    _write_dummy_evaluation_json(run_report_dir, 1992, 30, oa=0.89)
    _write_dummy_evaluation_json(run_report_dir, 2021, 30, oa=0.92)

    # 2. 调用导出
    index_path = export_classification(ctx, run_id, approved_keys)
    assert index_path.is_file()

    publish_dir = index_path.parent
    files_dir = publish_dir / "files"
    assert files_dir.is_dir()

    # 3. 验证 Shapefile 压缩包成员与属性表
    for key in approved_keys:
        year, res = key.year, key.resolution_m
        zip_path = files_dir / f"lulc_{year}_{res}m.zip"
        assert zip_path.is_file()

        with zipfile.ZipFile(zip_path, "r") as zf:
            namelist = zf.namelist()
            expected_members = {
                f"lulc_{year}_{res}m.shp",
                f"lulc_{year}_{res}m.shx",
                f"lulc_{year}_{res}m.dbf",
                f"lulc_{year}_{res}m.prj",
                f"lulc_{year}_{res}m.cpg",
            }
            assert expected_members.issubset(set(namelist))

            # 验证解压读取属性
            extract_dir = tmp_path / f"extracted_{year}_{res}"
            zf.extractall(extract_dir)
            shp_path = extract_dir / f"lulc_{year}_{res}m.shp"
            gdf = gpd.read_file(shp_path)

            assert set(["class_id", "class_name", "year", "area_km2"]).issubset(gdf.columns)
            assert len(gdf) > 0
            for cid in gdf["class_id"].unique():
                assert int(cid) in (1, 2, 3, 4)
            for yr in gdf["year"].unique():
                assert int(yr) == year
            assert (gdf["area_km2"] > 0).all()

    # 4. 验证 PNG 地图覆盖图（EPSG:3857 投影、RGBA 模式、透明通道与固定色值）
    for key in approved_keys:
        year, res = key.year, key.resolution_m
        png_path = files_dir / f"lulc_{year}_{res}m.png"
        assert png_path.is_file()

        img = Image.open(png_path)
        assert img.mode == "RGBA"
        img_arr = np.array(img)

        # 边缘应该存在全透明像元 (Alpha == 0)
        alpha_channel = img_arr[:, :, 3]
        assert np.any(alpha_channel == 0)

        # 内部有效分类像元 Alpha 必须为 255
        opaque_mask = alpha_channel == 255
        assert np.any(opaque_mask)

        # 验证有效像元颜色属于 COLOR_MAP_RGBA 允许的四类颜色之一
        opaque_pixels = img_arr[opaque_mask]
        valid_colors = set(COLOR_MAP_RGBA.values())
        unique_colors = {tuple(p) for p in opaque_pixels}
        assert unique_colors.issubset(valid_colors)

    # 5. 验证消融对比图 fig02_ablation.png
    fig_ablation = files_dir / "fig02_ablation.png"
    assert fig_ablation.is_file()
    assert fig_ablation.stat().st_size > 1000

    # 6. 验证 accuracy.json
    acc_path = publish_dir / "accuracy.json"
    assert acc_path.is_file()
    with open(acc_path, "r", encoding="utf-8") as f:
        acc_payload = json.load(f)

    assert acc_payload["run_id"] == run_id
    acc_data = acc_payload["data"]
    assert acc_data["class_order"] == [1, 2, 3, 4]
    assert acc_data["minimum_oa_exclusive"] == 0.75
    assert acc_data["target_oa_exclusive"] == 0.88
    assert len(acc_data["evaluations"]) == 2  # 包含两期评价
    years_in_acc = {e["year"] for e in acc_data["evaluations"]}
    assert years_in_acc == {1992, 2021}

    # 7. 验证 classification-index.json 的结构对齐
    with open(index_path, "r", encoding="utf-8") as f:
        idx_payload = json.load(f)

    assert idx_payload["run_id"] == run_id
    assert set(["run_id", "layers", "files", "figures", "steps"]).issubset(idx_payload.keys())

    # 7.1 验证 layers 数组
    layers = idx_payload["layers"]
    assert len(layers) == 3
    layer_map = {l["layer_id"]: l for l in layers}

    # 1992 30m 与 2021 30m 已核验，状态为 ready
    assert layer_map["lulc_1992_30m"]["ref"]["status"] == "ready"
    assert layer_map["lulc_1992_30m"]["ref"]["path"] == f"runs/{run_id}/files/lulc_1992_30m.png"
    assert layer_map["lulc_1992_30m"]["bounds_lonlat"] is not None
    assert layer_map["lulc_1992_30m"]["image_bounds_3857"] is not None

    assert layer_map["lulc_2021_30m"]["ref"]["status"] == "ready"
    assert layer_map["lulc_2021_30m"]["ref"]["path"] == f"runs/{run_id}/files/lulc_2021_30m.png"

    # 2021 15m 未核准，状态必须为 not_available
    assert layer_map["lulc_2021_15m"]["ref"]["status"] == "not_available"
    assert layer_map["lulc_2021_15m"]["ref"]["path"] is None
    assert layer_map["lulc_2021_15m"]["ref"]["reason"] == "not_verified"
    assert layer_map["lulc_2021_15m"]["bounds_lonlat"] is None
    assert layer_map["lulc_2021_15m"]["image_bounds_3857"] is None

    # 7.2 验证 figures
    figures = idx_payload["figures"]
    fig02 = next(f for f in figures if f["figure_id"] == "fig02_ablation")
    assert fig02["status"] == "ready"
    assert "fig02_ablation_file" in fig02["artifact_ids"]

    # 7.3 验证 files
    files = idx_payload["files"]
    file_ids = {f["artifact_id"] for f in files}
    assert "lulc_1992_30m_raster" in file_ids
    assert "lulc_1992_30m_zip" in file_ids
    assert "lulc_1992_30m_png" in file_ids
    assert "lulc_2021_30m_raster" in file_ids
    assert "lulc_2021_30m_zip" in file_ids
    assert "lulc_2021_30m_png" in file_ids
    assert "fig02_ablation_file" in file_ids

    # 检查 raster 元数据
    raster_artifact = next(f for f in files if f["artifact_id"] == "lulc_2021_30m_raster")
    assert raster_artifact["kind"] == "raster"
    assert raster_artifact["media_type"] == "image/tiff"
    assert raster_artifact["raster"]["crs"] == "EPSG:32648"
    assert raster_artifact["raster"]["resolution_m"] == 30
    assert raster_artifact["raster"]["nodata"] == 0

    # 7.4 验证 steps
    steps = idx_payload["steps"]
    step_ids = [s["step_id"] for s in steps]
    assert "classification" in step_ids
    assert "postprocess" in step_ids
    assert "independent_validation" in step_ids


def test_export_without_baselines_omits_ablation_figure(tmp_path: Path) -> None:
    """验证当缺少 baseline 栅格时，不生成消融图件并将 figure 标记为 not_available。"""
    ctx = make_case(tmp_path)
    run_id = "test-run-nobaseline"
    key_2021_30m = GridKey(2021, 30)

    run_output_dir = ctx.outputs / "optimized_classification" / run_id
    _create_synthetic_classification_raster(
        run_output_dir / "2021/30m/final/lulc_2021_30m.tif"
    )

    index_path = export_classification(ctx, run_id, [key_2021_30m])
    publish_dir = index_path.parent
    files_dir = publish_dir / "files"

    assert not (files_dir / "fig02_ablation.png").exists()

    with open(index_path, "r", encoding="utf-8") as f:
        idx = json.load(f)

    fig02 = next(f for f in idx["figures"] if f["figure_id"] == "fig02_ablation")
    assert fig02["status"] == "not_available"
    assert fig02["reason"] == "not_computed"
    assert fig02["artifact_ids"] == []
