"""像元级对照模型 (SVM 与 RF) 训练与推理测试模块 (C05)。

验证要求：
1. 类别范围：两模型在有效像元上的预测输出类别严格约束在 1..4；
2. 掩膜与 NoData：非有效像元 (valid_mask != 1) 输出值严格为 NoData 0；
3. 空间一致性：输出成果栅格的尺寸 (width, height)、CRS、仿射变换与数据类型 (Byte/UInt8) 与输入网格完全一致；
4. 分块一致性：改变推理分块大小 (如 block_size=16 与 block_size=48) 生成完全相同的像元预测结果；
5. 分辨率门禁：当传入 15m 网格 ((2021, 15)) 时，严格返回空字典 {}，禁止执行像元级对照训练；
6. 产物完整性：包含 {model_id}.joblib, {model_id}.json 与 {model_id}.tif，元数据记录完备。
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

# 确保 GDAL/PROJ 环境变量在 Windows 环境下就绪
if "GDAL_DATA" not in os.environ:
    _conda_gdal_data = Path(sys.executable).parent / "Library" / "share" / "gdal"
    if _conda_gdal_data.exists():
        os.environ["GDAL_DATA"] = str(_conda_gdal_data)

import geopandas as gpd
import joblib
import numpy as np
import pandas as pd
import pytest
import rasterio
from rasterio.features import rasterize

from rs_urban.contracts import ProjectContext
from rs_urban.optimized_classification.baselines import train_predict_baselines
from rs_urban.optimized_classification.contracts import (
    CLASS_ORDER,
    FEATURE_NAMES,
    FEATURE_SCHEMA_ID,
    GridKey,
    Inputs,
    SampleFiles,
)
from tests.optimized_classification.factory import (
    HOLDOUT_GROUP_IDS,
    TARGET_CRS,
    TRAIN_GROUP_IDS,
    make_case,
)


def _load_case_inputs(ctx: ProjectContext, key: GridKey) -> Inputs:
    """从测试上下文中提取 Inputs 容器。"""
    proc_dir = ctx.data / "processed" / "optimized_classification"
    return Inputs(
        key=key,
        features=proc_dir / str(key.year) / f"{key.resolution_m}m" / "features.tif",
        valid_mask=proc_dir / str(key.year) / f"{key.resolution_m}m" / "valid_features.tif",
        grid=proc_dir / "grids" / f"grid_{key.resolution_m}m.json",
        metadata=proc_dir / str(key.year) / f"{key.resolution_m}m" / "features.json",
    )


def _prepare_samples_for_baselines(
    ctx: ProjectContext,
    key: GridKey,
    inputs: Inputs,
) -> SampleFiles:
    """提取像元级训练点生成标准 train_pixels.csv 与 holdout_mask.tif。"""
    labels_path = ctx.data / "samples" / "optimized_classification" / str(key.year) / "labels.gpkg"
    gdf = gpd.read_file(labels_path, layer="labels")

    with rasterio.open(inputs.valid_mask) as src:
        h, w = src.height, src.width
        trans = src.transform

        holdout_gdf = gdf[gdf["group_id"].isin(HOLDOUT_GROUP_IDS)]
        holdout_mask = rasterize(
            [(g, 1) for g in holdout_gdf.geometry],
            out_shape=(h, w),
            transform=trans,
            fill=0,
            dtype="uint8",
        )

        train_gdf = gdf[gdf["group_id"].isin(TRAIN_GROUP_IDS)].reset_index(drop=True)
        train_idx_raster = rasterize(
            [(geom, idx + 1) for idx, geom in enumerate(train_gdf.geometry)],
            out_shape=(h, w),
            transform=trans,
            fill=0,
            dtype="int32",
        )

    samples_dir = ctx.scratch / f"baseline_samples_{key.year}_{key.resolution_m}m"
    samples_dir.mkdir(parents=True, exist_ok=True)

    holdout_tif = samples_dir / "holdout_mask.tif"
    with rasterio.open(
        holdout_tif,
        "w",
        driver="GTiff",
        height=h,
        width=w,
        count=1,
        dtype="uint8",
        transform=trans,
        crs=TARGET_CRS,
        nodata=0,
    ) as dst:
        dst.write(holdout_mask, 1)

    train_rows = []
    for r in range(h):
        for c in range(w):
            idx_val = train_idx_raster[r, c]
            if idx_val > 0:
                row_data = train_gdf.iloc[idx_val - 1]
                train_rows.append(
                    {
                        "sample_id": f"s_{key.year}_{key.resolution_m}_{r}_{c}",
                        "group_id": row_data["group_id"],
                        "row": r,
                        "col": c,
                        "class_id": int(row_data["class_id"]),
                        "origin": "manual",
                        "source_roi_id": row_data["roi_id"],
                    }
                )

    train_csv = samples_dir / "train_pixels.csv"
    pd.DataFrame(train_rows).to_csv(train_csv, index=False)

    return SampleFiles(train_csv=train_csv, holdout_mask=holdout_tif)


def test_baselines_15m_returns_empty(tmp_path: Path) -> None:
    """契约验证：传入 15m 网格直接返回空字典 {}。"""
    ctx = make_case(tmp_path)
    key_15m = GridKey(2021, 15)
    inputs_15m = _load_case_inputs(ctx, key_15m)
    samples = _prepare_samples_for_baselines(ctx, key_15m, inputs_15m)

    out_dir = ctx.outputs / "2021" / "15m" / "baselines"
    result = train_predict_baselines(ctx, inputs_15m, samples, out_dir)
    assert result == {}


def test_baselines_train_and_predict_30m(tmp_path: Path) -> None:
    """验证两对照模型输出类别在 1..4、NoData=0、栅格网格与输入一致及元数据完备性。"""
    ctx = make_case(tmp_path)
    key = GridKey(2021, 30)
    inputs = _load_case_inputs(ctx, key)
    samples = _prepare_samples_for_baselines(ctx, key, inputs)

    out_dir = ctx.outputs / "2021" / "30m" / "baselines"
    results = train_predict_baselines(ctx, inputs, samples, out_dir, block_size=24)

    # 1. 验证返回字典键与成果存在性
    assert set(results.keys()) == {"svm_6band", "rf_indices"}
    svm_tif = results["svm_6band"]
    rf_tif = results["rf_indices"]

    assert svm_tif.is_file()
    assert rf_tif.is_file()

    # 2. 检查生成的持久化模型与元数据文件
    target_dir = svm_tif.parent
    for m_id in ("svm_6band", "rf_indices"):
        joblib_path = target_dir / f"{m_id}.joblib"
        json_path = target_dir / f"{m_id}.json"
        assert joblib_path.is_file()
        assert json_path.is_file()

        # 模型可正常重载
        loaded_model = joblib.load(joblib_path)
        assert hasattr(loaded_model, "predict")

        # 检查元数据 JSON 字段规范
        with open(json_path, encoding="utf-8") as f:
            meta = json.load(f)
        assert meta["model_id"] == m_id
        assert meta["year"] == 2021
        assert meta["resolution_m"] == 30
        assert meta["feature_schema_id"] == FEATURE_SCHEMA_ID
        assert meta["class_order"] == list(CLASS_ORDER)
        assert meta["train_sample_count"] > 0
        assert "parameters" in meta
        assert "library_versions" in meta

    # 3. 读取输入掩膜以检验输出栅格
    with rasterio.open(inputs.valid_mask) as vm_src:
        vm_arr = vm_src.read(1)
        expected_shape = (vm_src.height, vm_src.width)
        expected_crs = vm_src.crs
        expected_transform = vm_src.transform

    # 4. 逐个验证成果栅格属性
    for m_id, tif_path in [("svm_6band", svm_tif), ("rf_indices", rf_tif)]:
        with rasterio.open(tif_path) as dst:
            assert dst.shape == expected_shape
            assert dst.crs == expected_crs
            assert dst.transform == expected_transform
            assert dst.dtypes[0] == "uint8"
            assert dst.nodata == 0

            pred_data = dst.read(1)

            # 核心断言 1：非有效像元严格为 NoData 0
            assert np.all(pred_data[vm_arr != 1] == 0), f"{m_id} invalid pixels did not have value 0!"

            # 核心断言 2：有效像元预测值严格落在类别集合 {1, 2, 3, 4} 内
            valid_preds = pred_data[vm_arr == 1]
            unique_valid_preds = set(np.unique(valid_preds))
            assert unique_valid_preds.issubset(set(CLASS_ORDER)), (
                f"{m_id} valid pixels contained values outside 1..4: {unique_valid_preds}"
            )
            # 由于合成数据四类均清晰可分，有效预测应涵盖所有四类
            assert unique_valid_preds == set(CLASS_ORDER), (
                f"{m_id} valid pixels did not cover all 4 classes: {unique_valid_preds}"
            )


def test_baselines_block_prediction_consistency(tmp_path: Path) -> None:
    """验证改变分块推理大小 (如 block_size=16 与 block_size=48) 结果严格逐像元一致。"""
    ctx = make_case(tmp_path)
    key = GridKey(1992, 30)
    inputs = _load_case_inputs(ctx, key)
    samples = _prepare_samples_for_baselines(ctx, key, inputs)

    out_dir_16 = ctx.outputs / "test_block_16"
    out_dir_48 = ctx.outputs / "test_block_48"

    res_16 = train_predict_baselines(ctx, inputs, samples, out_dir_16, block_size=16)
    res_48 = train_predict_baselines(ctx, inputs, samples, out_dir_48, block_size=48)

    for m_id in ("svm_6band", "rf_indices"):
        with rasterio.open(res_16[m_id]) as src16, rasterio.open(res_48[m_id]) as src48:
            data_16 = src16.read(1)
            data_48 = src48.read(1)
            assert np.array_equal(data_16, data_48), (
                f"Prediction mismatch between block_size 16 and 48 for model {m_id}!"
            )
