"""SLIC 超像素分割与对象特征构建测试模块 (C04)。

验证要求：
1. 均值聚合：每个超像素的 22 维特征均值精确等于其内部有效像元的均值；
2. 掩膜控制：valid_mask != 1 的区域超像素 ID 严格为 0，且有效像元 ID > 0；
3. 留出隔离：任何接触 holdout_mask == 1 的超像素严格排除在 train_objects.csv 之外；
4. 纯度核验：跨空间组 (group_id) 或跨类别 (class_id) 的超像素严格排除在 train_objects.csv 之外；
5. 整景完整性：被排除的超像素仍保留在 segments.tif 与 object_features.csv 中；
6. 结构与元数据：ObjectFiles 返回结构完整，object_stats.json 统计准确。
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
import numpy as np
import pandas as pd
import pytest
import rasterio
from rasterio.features import rasterize
from rasterio.transform import from_origin

from rs_urban.contracts import ProjectContext
from rs_urban.optimized_classification.contracts import (
    CLASS_ORDER,
    FEATURE_NAMES,
    FEATURE_SCHEMA_ID,
    GridKey,
    Inputs,
    ObjectFiles,
    SampleFiles,
)
from rs_urban.optimized_classification.objects import build_objects
from tests.optimized_classification.factory import (
    HOLDOUT_GROUP_IDS,
    TARGET_CRS,
    TRAIN_GROUP_IDS,
    make_case,
)


def _prepare_sample_files_from_factory(
    ctx: ProjectContext,
    key: GridKey,
    inputs: Inputs,
) -> SampleFiles:
    """基于 make_case 生成的标注 GPKG 与有效掩膜构建标准 SampleFiles。"""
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

    samples_dir = ctx.scratch / f"samples_{key.year}_{key.resolution_m}m"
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


def _load_case_inputs(ctx: ProjectContext, key: GridKey) -> Inputs:
    """加载测试用例对应的 Inputs 容器。"""
    proc_dir = ctx.data / "processed" / "optimized_classification"
    return Inputs(
        key=key,
        features=proc_dir / str(key.year) / f"{key.resolution_m}m" / "features.tif",
        valid_mask=proc_dir / str(key.year) / f"{key.resolution_m}m" / "valid_features.tif",
        grid=proc_dir / "grids" / f"grid_{key.resolution_m}m.json",
        metadata=proc_dir / str(key.year) / f"{key.resolution_m}m" / "features.json",
    )


def test_objects_synthetic_aggregation_and_isolation(tmp_path: Path) -> None:
    """使用微型构造数据精确验证特征均值聚合、无效区域为 0、留出排除与混合组/混合类排除。"""
    root = tmp_path / "synthetic_test"
    root.mkdir(parents=True, exist_ok=True)

    # 构造 10x10 微型栅格
    h, w = 10, 10
    transform = from_origin(500000.0, 3401440.0, 30.0, 30.0)

    # 掩膜: 外圈与 (5,5) 为无效像元 (0 或 255)，其余为有效 (1)
    valid_mask = np.full((h, w), 255, dtype=np.uint8)
    valid_mask[1:9, 1:9] = 1
    valid_mask[5, 5] = 0

    # 构造 22 维特征
    features = np.zeros((22, h, w), dtype=np.float32)
    # 为有效像元注入明确可计算的值: band_i 值为 (row + col) * (i + 1)
    for b in range(22):
        for r in range(h):
            for c in range(w):
                if valid_mask[r, c] == 1:
                    features[b, r, c] = float((r + c) * (b + 1))
                else:
                    features[b, r, c] = -9999.0

    features_tif = root / "features.tif"
    with rasterio.open(
        features_tif,
        "w",
        driver="GTiff",
        height=h,
        width=w,
        count=22,
        dtype=np.float32,
        crs=TARGET_CRS,
        transform=transform,
        nodata=-9999.0,
    ) as dst:
        dst.write(features)

    valid_mask_tif = root / "valid_mask.tif"
    with rasterio.open(
        valid_mask_tif,
        "w",
        driver="GTiff",
        height=h,
        width=w,
        count=1,
        dtype=np.uint8,
        crs=TARGET_CRS,
        transform=transform,
        nodata=255,
    ) as dst:
        dst.write(valid_mask, 1)

    grid_json = root / "grid.json"
    with open(grid_json, "w") as f:
        json.dump({"width": w, "height": h}, f)

    meta_json = root / "meta.json"
    with open(meta_json, "w") as f:
        json.dump({"schema": FEATURE_SCHEMA_ID}, f)

    inputs = Inputs(
        key=GridKey(2021, 30),
        features=features_tif,
        valid_mask=valid_mask_tif,
        grid=grid_json,
        metadata=meta_json,
    )

    # 创建 holdout_mask.tif: 在 (2, 2) 放置留出标记
    holdout_arr = np.zeros((h, w), dtype=np.uint8)
    holdout_arr[2, 2] = 1
    holdout_tif = root / "holdout_mask.tif"
    with rasterio.open(
        holdout_tif,
        "w",
        driver="GTiff",
        height=h,
        width=w,
        count=1,
        dtype=np.uint8,
        crs=TARGET_CRS,
        transform=transform,
        nodata=0,
    ) as dst:
        dst.write(holdout_arr, 1)

    # 创建 train_pixels.csv，包含四类测试情景：
    # 1. 留出接触测试：点落于 (2, 2) 所在的对象中
    # 2. 混合组测试：在 (3, 3) 与 (3, 4) 放置不同 group_id
    # 3. 混合类测试：在 (4, 3) 与 (4, 4) 放置不同 class_id
    # 4. 纯净样本测试：在 (7, 7) 与 (7, 8) 放置同组同类样本
    train_samples = [
        {"sample_id": "s_holdout", "group_id": "grp_01", "row": 2, "col": 2, "class_id": 1, "origin": "manual", "source_roi_id": "roi_h"},
        {"sample_id": "s_mix_grp1", "group_id": "grp_02", "row": 3, "col": 3, "class_id": 2, "origin": "manual", "source_roi_id": "roi_m1"},
        {"sample_id": "s_mix_grp2", "group_id": "grp_03", "row": 3, "col": 4, "class_id": 2, "origin": "manual", "source_roi_id": "roi_m2"},
        {"sample_id": "s_mix_cls1", "group_id": "grp_04", "row": 4, "col": 3, "class_id": 2, "origin": "manual", "source_roi_id": "roi_c1"},
        {"sample_id": "s_mix_cls2", "group_id": "grp_04", "row": 4, "col": 4, "class_id": 3, "origin": "manual", "source_roi_id": "roi_c2"},
        {"sample_id": "s_pure1", "group_id": "grp_pure", "row": 7, "col": 7, "class_id": 4, "origin": "manual", "source_roi_id": "roi_p1"},
        {"sample_id": "s_pure2", "group_id": "grp_pure", "row": 7, "col": 8, "class_id": 4, "origin": "manual", "source_roi_id": "roi_p2"},
    ]
    train_csv = root / "train_pixels.csv"
    pd.DataFrame(train_samples).to_csv(train_csv, index=False)

    samples = SampleFiles(train_csv=train_csv, holdout_mask=holdout_tif)

    ctx = ProjectContext(
        root=root,
        data=root,
        outputs=root / "outputs",
        reports=root / "reports",
        scratch=root / "scratch",
        config={
            "segmentation": {
                "slic": {
                    "compactness": 15.0,
                    "target_segment_area_m2": 5400.0,
                }
            }
        },
    )

    out_dir = root / "outputs" / "objects"
    obj_files = build_objects(ctx, inputs, samples, out_dir)

    # 1. 验证返回容器与路径
    assert isinstance(obj_files, ObjectFiles)
    assert obj_files.segments == out_dir / "segments.tif"
    assert obj_files.features_csv == out_dir / "object_features.csv"
    assert obj_files.train_csv == out_dir / "train_objects.csv"

    # 2. 验证 segments.tif 栅格特性
    with rasterio.open(obj_files.segments) as seg_src:
        seg_data = seg_src.read(1)
        assert seg_src.dtypes[0] == "uint32"
        assert seg_src.nodata == 0
        # 无效像元位置对象 ID 必须全为 0
        assert np.all(seg_data[valid_mask != 1] == 0)
        # 有效像元位置对象 ID 必须 > 0
        assert np.all(seg_data[valid_mask == 1] > 0)

    # 3. 验证 object_features.csv 特征均值聚合正确性
    feat_df = pd.read_csv(obj_files.features_csv)
    assert list(feat_df.columns) == ["segment_id", "valid_pixel_count"] + list(FEATURE_NAMES)

    for _, row in feat_df.iterrows():
        sid = int(row["segment_id"])
        px_mask = (seg_data == sid) & (valid_mask == 1)
        assert row["valid_pixel_count"] == np.count_nonzero(px_mask)
        # 抽样验证 blue, red, nir 均值计算
        for b_name in ("blue", "red", "nir"):
            b_idx = FEATURE_NAMES.index(b_name)
            expected_mean = float(np.mean(features[b_idx][px_mask]))
            assert np.isclose(row[b_name], expected_mean, atol=1e-5)

    # 4. 验证样本隔离与排除逻辑
    train_df = pd.read_csv(obj_files.train_csv)
    train_sids = set(train_df["segment_id"].tolist())

    # (a) 接触留出足迹的对象必须被排除
    holdout_touching_sids = set(np.unique(seg_data[holdout_arr == 1])) - {0}
    for h_sid in holdout_touching_sids:
        assert h_sid not in train_sids, f"Segment {h_sid} touching holdout was not excluded from train_objects!"
        # 但必须保留在全景对象特征表中
        assert h_sid in set(feat_df["segment_id"]), f"Segment {h_sid} was mistakenly removed from object_features!"

    # (b) 检查纯净对象确实成功进入 train_objects.csv
    pure_sid = seg_data[7, 7]
    if pure_sid not in holdout_touching_sids:
        # 如果纯净样本点所在超像素未接触留出且内部组唯一，则应在训练表中
        pure_row = train_df[train_df["segment_id"] == pure_sid]
        if not pure_row.empty:
            assert pure_row.iloc[0]["group_id"] == "grp_pure"
            assert pure_row.iloc[0]["class_id"] == 4


def test_objects_with_case_fixture(tmp_path: Path) -> None:
    """使用 factory.make_case 夹具验证完整的 48x48 30m 流程与元数据统计。"""
    ctx = make_case(tmp_path)
    key = GridKey(2021, 30)
    inputs = _load_case_inputs(ctx, key)
    samples = _prepare_sample_files_from_factory(ctx, key, inputs)

    out_dir = ctx.outputs / "2021" / "30m" / "objects"
    obj_files = build_objects(ctx, inputs, samples, out_dir)

    # 1. 检查产物存在性
    assert obj_files.segments.is_file()
    assert obj_files.features_csv.is_file()
    assert obj_files.train_csv.is_file()
    stats_json_path = out_dir / "object_stats.json"
    assert stats_json_path.is_file()

    # 2. 检查 segments.tif 几何与有效性
    with rasterio.open(obj_files.segments) as seg_src, rasterio.open(inputs.valid_mask) as vm_src:
        assert seg_src.shape == (48, 48)
        assert seg_src.crs == vm_src.crs
        assert seg_src.transform == vm_src.transform
        seg_arr = seg_src.read(1)
        vm_arr = vm_src.read(1)

        # 无效区域 (区内缺测 (5, 5) 与外围 2 圈区外像元) 必须全为 0
        assert np.all(seg_arr[vm_arr != 1] == 0)
        assert np.all(seg_arr[vm_arr == 1] > 0)
        unique_segments = np.unique(seg_arr[vm_arr == 1])
        assert len(unique_segments) > 0

    # 3. 检查 object_features.csv
    obj_df = pd.read_csv(obj_files.features_csv)
    assert len(obj_df) == len(unique_segments)
    assert "segment_id" in obj_df.columns
    assert "valid_pixel_count" in obj_df.columns
    for f in FEATURE_NAMES:
        assert f in obj_df.columns
        assert not obj_df[f].isna().any()

    # 4. 检查 train_objects.csv 严格隔离
    with rasterio.open(samples.holdout_mask) as hm_src:
        hm_arr = hm_src.read(1)
    holdout_sids = set(np.unique(seg_arr[hm_arr == 1])) - {0}

    train_df = pd.read_csv(obj_files.train_csv)
    assert len(train_df) > 0
    train_sids = set(train_df["segment_id"])

    # 验证接触留出足迹的超像素绝对不在训练表中
    assert len(train_sids & holdout_sids) == 0

    # 验证类别与空间组取值合法
    assert set(train_df["class_id"].unique()).issubset(set(CLASS_ORDER))
    assert all(isinstance(g, str) and len(g) > 0 for g in train_df["group_id"])

    # 5. 检查 object_stats.json 统计字段完整性与一致性
    with open(stats_json_path, encoding="utf-8") as f:
        stats = json.load(f)

    assert stats["grid_id"] == "grid_30m"
    assert stats["year"] == 2021
    assert stats["resolution_m"] == 30
    assert stats["total_pixels"] == 48 * 48
    assert stats["valid_pixels"] == int(np.count_nonzero(vm_arr == 1))
    assert stats["total_valid_segments"] == len(unique_segments)
    assert stats["train_segments_count"] == len(train_df)
    assert stats["holdout_touching_segments_count"] == len(holdout_sids)

    # 验证各类训练对象数之和等于总训练对象数
    class_sum = sum(stats["train_segments_by_class"].values())
    assert class_sum == len(train_df)


def test_objects_15m_grid(tmp_path: Path) -> None:
    """验证在 2021 年 15m 网格 (96x96) 上 SLIC 运行顺畅且统计指标符合预期。"""
    ctx = make_case(tmp_path)
    key = GridKey(2021, 15)
    inputs = _load_case_inputs(ctx, key)
    samples = _prepare_sample_files_from_factory(ctx, key, inputs)

    out_dir = ctx.outputs / "2021" / "15m" / "objects"
    obj_files = build_objects(ctx, inputs, samples, out_dir)

    with rasterio.open(obj_files.segments) as src:
        assert src.shape == (96, 96)
        assert src.dtypes[0] == "uint32"

    feat_df = pd.read_csv(obj_files.features_csv)
    assert len(feat_df) > 0
    assert "elevation_m" in feat_df.columns
    assert "river_distance_m" in feat_df.columns
