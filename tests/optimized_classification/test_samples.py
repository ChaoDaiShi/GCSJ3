"""样本空间分组、采样落点与 CVA 迁移单元测试模块 (C03)。

依据 2026-11-10 优化分类并发开发计划 (C03 验收断言)：
1. 验证 freeze_split 跨年份同组归属严格一致，每类满足独立留出至少 2 组；
2. 验证 30m 与 15m 分辨率不拆组，同组像元在不同分辨率保持完全相同的划分归属；
3. 验证 CVA 变化矢量分析仅接收 2021 训练组内同类别且欧氏模长不超过第 30 百分位阈值的候选；
4. 验证无效掩膜（0 区内缺测与 255 区外）严格不进入训练与独立评价；
5. 验证交付给模型训练阶段的 SampleFiles 仅含训练表与无类别足迹掩膜，绝不泄露留出标签。
"""

from __future__ import annotations

import csv
import json
import os
import sys
from pathlib import Path

# 保证 GDAL_DATA 环境变量
if "GDAL_DATA" not in os.environ:
    _gdal_data = Path(sys.executable).parent / "Library" / "share" / "gdal"
    if _gdal_data.exists():
        os.environ["GDAL_DATA"] = str(_gdal_data)

import geopandas as gpd
import numpy as np
import pytest
import rasterio

from rs_urban.contracts import ProjectContext
from rs_urban.optimized_classification.contracts import (
    CLASS_ORDER,
    GridKey,
    Inputs,
    SampleFiles,
)
from rs_urban.optimized_classification.inputs import load_inputs
from rs_urban.optimized_classification.samples import (
    build_pixel_samples,
    freeze_split,
)
from tests.optimized_classification.factory import (
    ALL_GROUP_IDS,
    CVA_CANDIDATES,
    HOLDOUT_GROUP_IDS,
    TARGET_CRS,
    TRAIN_GROUP_IDS,
    make_case,
)

pytestmark = [
    pytest.mark.filterwarnings("ignore::PendingDeprecationWarning"),
    pytest.mark.filterwarnings("ignore::rasterio.errors.RasterioDeprecationWarning"),
]


@pytest.fixture
def case_ctx(tmp_path: Path) -> ProjectContext:
    """提供基于隔离临时目录构建的测试案例上下文。"""
    return make_case(tmp_path)


def test_freeze_split_cross_year_consistency_and_holdout(case_ctx: ProjectContext) -> None:
    """验证 freeze_split 生成的划分方案跨年份严格一致，且每类留出组数 >= 2。"""
    run_id = "run_test_split"
    split_path = freeze_split(case_ctx, run_id=run_id, seed=42)

    assert split_path.is_file()
    expected_path = case_ctx.reports / "optimized_classification" / run_id / "samples" / "split.json"
    assert split_path.resolve() == expected_path.resolve()

    with open(split_path, "r", encoding="utf-8") as f:
        split_data = json.load(f)

    assert split_data["sample_version"] == "v1"
    assert split_data["split_id"] == "spatial_stratified_v1"
    assert split_data["seed"] == 42
    assert split_data["total_groups"] == 36

    groups = split_data["groups"]
    assert len(groups) == 36
    # 验证全部 36 个空间组均已分配
    assert set(groups.keys()) == set(ALL_GROUP_IDS)

    # 验证两期 labels.gpkg 中相同 group_id 归属绝对一致
    labels_92 = gpd.read_file(case_ctx.data / "samples" / "optimized_classification" / "1992" / "labels.gpkg", layer="labels")
    labels_21 = gpd.read_file(case_ctx.data / "samples" / "optimized_classification" / "2021" / "labels.gpkg", layer="labels")

    common_groups = set(labels_92["group_id"]).intersection(set(labels_21["group_id"]))
    assert len(common_groups) == 36
    for gid in common_groups:
        assert groups[gid] in ("train", "holdout")

    # 验证每类独立留出组 >= 2，且符合 6 组训练、3 组留出设计
    for c in CLASS_ORDER:
        c_groups = [g for g in groups.keys() if f"grp_c{c}_" in g]
        assert len(c_groups) == 9
        train_c = [g for g in c_groups if groups[g] == "train"]
        holdout_c = [g for g in c_groups if groups[g] == "holdout"]
        assert len(holdout_c) >= 2
        assert len(train_c) == 6
        assert len(holdout_c) == 3
        # 验证 01..06 训练组，07..09 留出组
        assert set(train_c) == {f"grp_c{c}_{i:02d}" for i in range(1, 7)}
        assert set(holdout_c) == {f"grp_c{c}_{i:02d}" for i in range(7, 10)}


def test_30m_15m_no_group_splitting(case_ctx: ProjectContext) -> None:
    """验证 2021 年 30m 与 15m 分辨率严格按照地块组归属，不拆组、不跨子集。"""
    run_id = "run_test_multires"
    split_path = freeze_split(case_ctx, run_id=run_id, seed=42)

    # 加载 30m 与 15m Inputs
    inp_30m = load_inputs(case_ctx, GridKey(2021, 30))
    inp_15m = load_inputs(case_ctx, GridKey(2021, 15))

    # 分别构建像元样本
    samples_30m = build_pixel_samples(case_ctx, run_id, inp_30m, split_path)
    samples_15m = build_pixel_samples(case_ctx, run_id, inp_15m, split_path)

    # 读取 30m 样本表
    with open(samples_30m.train_csv, "r", encoding="utf-8") as f:
        train_30m = list(csv.DictReader(f))
    holdout_30m_path = case_ctx.reports / "optimized_classification" / run_id / "2021" / "30m" / "holdout" / "holdout_pixels.csv"
    with open(holdout_30m_path, "r", encoding="utf-8") as f:
        holdout_30m = list(csv.DictReader(f))

    # 读取 15m 样本表
    with open(samples_15m.train_csv, "r", encoding="utf-8") as f:
        train_15m = list(csv.DictReader(f))
    holdout_15m_path = case_ctx.reports / "optimized_classification" / run_id / "2021" / "15m" / "holdout" / "holdout_pixels.csv"
    with open(holdout_15m_path, "r", encoding="utf-8") as f:
        holdout_15m = list(csv.DictReader(f))

    # 提取各子集的地块组集合
    train_groups_30m = set(x["group_id"] for x in train_30m)
    holdout_groups_30m = set(x["group_id"] for x in holdout_30m)
    train_groups_15m = set(x["group_id"] for x in train_15m)
    holdout_groups_15m = set(x["group_id"] for x in holdout_15m)

    # 1. 验证组级别完全无交集
    assert len(train_groups_30m.intersection(holdout_groups_30m)) == 0
    assert len(train_groups_15m.intersection(holdout_groups_15m)) == 0

    # 2. 验证 30m 与 15m 的训练组完全一致，留出组完全一致 (不拆组)
    assert train_groups_30m == train_groups_15m
    assert holdout_groups_30m == holdout_groups_15m
    assert train_groups_30m == set(TRAIN_GROUP_IDS)
    assert holdout_groups_30m == set(HOLDOUT_GROUP_IDS)


def test_invalid_mask_pixels_excluded(case_ctx: ProjectContext) -> None:
    """验证质量掩膜中的缺测(0)与区外(255)像元严格不进入训练表与独立评价表。"""
    run_id = "run_test_mask"
    split_path = freeze_split(case_ctx, run_id=run_id, seed=42)
    inp = load_inputs(case_ctx, GridKey(2021, 30))

    samples = build_pixel_samples(case_ctx, run_id, inp, split_path)

    # 读取 valid_mask 栅格
    with rasterio.open(inp.valid_mask) as src:
        valid_mask = src.read(1)

    # 读取 train_pixels.csv 与 holdout_pixels.csv
    with open(samples.train_csv, "r", encoding="utf-8") as f:
        train_rows = list(csv.DictReader(f))
    holdout_csv = case_ctx.reports / "optimized_classification" / run_id / "2021" / "30m" / "holdout" / "holdout_pixels.csv"
    with open(holdout_csv, "r", encoding="utf-8") as f:
        holdout_rows = list(csv.DictReader(f))

    # 验证每一个输出像元的有效掩膜值严格为 1
    for r in train_rows:
        row_idx = int(r["row"])
        col_idx = int(r["col"])
        assert valid_mask[row_idx, col_idx] == 1, f"Invalid pixel ({row_idx}, {col_idx}) in train_pixels.csv"

    for r in holdout_rows:
        row_idx = int(r["row"])
        col_idx = int(r["col"])
        assert valid_mask[row_idx, col_idx] == 1, f"Invalid pixel ({row_idx}, {col_idx}) in holdout_pixels.csv"

    # 特别验证 (5, 5) 缺测像元与 (0, 0) 区外像元均未被采集
    train_coords = set((int(r["row"]), int(r["col"])) for r in train_rows)
    holdout_coords = set((int(r["row"]), int(r["col"])) for r in holdout_rows)

    assert (5, 5) not in train_coords
    assert (5, 5) not in holdout_coords
    assert (0, 0) not in train_coords
    assert (0, 0) not in holdout_coords


def test_cva_transfer_logic(case_ctx: ProjectContext) -> None:
    """验证 1992 年 CVA 变化矢量分析迁移逻辑：
    1. 候选池仅包含 2021 训练组（grp_c1_07 独立留出组被严格排除）；
    2. 阈值计算为第 30 百分位 (0.05)；
    3. grp_c1_01 (低变化同类) 与 grp_c1_02 (并列阈值同类) 满足迁移条件；
    4. grp_c1_03 (CLCD 类别不符) 被准确拒绝；
    5. 当 1992 年未预先标注该位置时，作为 origin='cva_transfer' 进入 1992 训练集；
    6. 同位置已有人工 1992 标注时，保留人工标注 (origin='manual')。
    """
    run_id = "run_test_cva"

    # 为检验 cva_transfer 实际写表，我们将 1992 labels 中的 grp_c1_01 和 grp_c1_02 移除，
    # 模拟真实场景中 1992 年未进行历史人工判读，依赖 CVA 迁移补样
    labels_92_path = case_ctx.data / "samples" / "optimized_classification" / "1992" / "labels.gpkg"
    gdf_92 = gpd.read_file(labels_92_path, layer="labels")
    # 仅移除 grp_c1_01 和 grp_c1_02 供迁移写入，保留其余组
    gdf_92_modified = gdf_92[~gdf_92["group_id"].isin(["grp_c1_01", "grp_c1_02"])].copy()
    gdf_92_modified.to_file(labels_92_path, layer="labels", driver="GPKG")

    split_path = freeze_split(case_ctx, run_id=run_id, seed=42)
    inp_92 = load_inputs(case_ctx, GridKey(1992, 30))

    samples_92 = build_pixel_samples(case_ctx, run_id, inp_92, split_path)

    # 1. 验证 sampling.json 审计记录
    sampling_json_path = case_ctx.reports / "optimized_classification" / run_id / "1992" / "30m" / "sampling.json"
    assert sampling_json_path.is_file()
    with open(sampling_json_path, "r", encoding="utf-8") as f:
        sampling_report = json.load(f)

    cva_info = sampling_report["cva"]
    assert cva_info["enabled"] is True
    # 24 个训练组 x 4 像元 = 96 个候选像元
    assert cva_info["candidate_count"] == 96
    assert np.isclose(cva_info["threshold"], 0.05, atol=1e-5)

    # 2. 读取 1992 train_pixels.csv 并验证迁移结果
    with open(samples_92.train_csv, "r", encoding="utf-8") as f:
        train_rows = list(csv.DictReader(f))

    cva_rows = [r for r in train_rows if r["origin"] == "cva_transfer"]
    manual_rows = [r for r in train_rows if r["origin"] == "manual"]

    # grp_c1_01 (4 像元) 与 grp_c1_02 (4 像元) 因 1992 无人工标注，成功作为 cva_transfer 迁入
    cva_transferred_groups = set(r["group_id"] for r in cva_rows)
    assert "grp_c1_01" in cva_transferred_groups
    assert "grp_c1_02" in cva_transferred_groups

    # grp_c1_03 (CLCD 类别不符) 绝对没有被迁移
    assert "grp_c1_03" not in cva_transferred_groups

    # grp_c1_07 (独立留出组) 绝对没有被迁移
    assert "grp_c1_07" not in cva_transferred_groups

    # 3. 验证同位置有人工 1992 标注时保留人工标注
    # grp_c1_04 在 1992 labels 中保留了人工标注，且其在 2021 的 delta 也很小 (0.01 <= 0.05)
    # 其在 train_pixels.csv 中的 origin 必须为 'manual'
    grp_c1_04_rows = [r for r in train_rows if r["group_id"] == "grp_c1_04"]
    assert len(grp_c1_04_rows) > 0
    for r in grp_c1_04_rows:
        assert r["origin"] == "manual"


def test_model_sample_files_contract_no_holdout_leakage(case_ctx: ProjectContext) -> None:
    """验证交付给下游模型阶段的 SampleFiles 契约严格不泄露留出标签。"""
    run_id = "run_test_leakage"
    split_path = freeze_split(case_ctx, run_id=run_id, seed=42)
    inp = load_inputs(case_ctx, GridKey(2021, 30))

    samples = build_pixel_samples(case_ctx, run_id, inp, split_path)

    # 1. 验证 SampleFiles 结构：仅包含 train_csv 和 holdout_mask，绝不包含 holdout_csv
    assert isinstance(samples, SampleFiles)
    assert hasattr(samples, "train_csv")
    assert hasattr(samples, "holdout_mask")
    assert not hasattr(samples, "holdout_csv")
    assert not hasattr(samples, "holdout_pixels")

    # 2. 验证 holdout_mask.tif 格式与内容
    assert samples.holdout_mask.is_file()
    with rasterio.open(samples.holdout_mask) as src:
        assert src.count == 1
        assert src.dtypes[0] == "uint8"
        # 绝不含类别名称描述或多个波段
        assert src.descriptions == (None,) or src.descriptions == ("",)
        data = src.read(1)
        unique_vals = set(np.unique(data))
        # 严格只允许 0 和 1 两个二值标识
        assert unique_vals.issubset({0, 1})

    # 3. 验证 train_pixels.csv 中的像元坐标与 holdout_mask == 1 完全不相交
    with open(samples.train_csv, "r", encoding="utf-8") as f:
        train_rows = list(csv.DictReader(f))

    for r in train_rows:
        row_idx = int(r["row"])
        col_idx = int(r["col"])
        # 训练像元绝对不能落在留出地块足迹 (holdout_mask == 1) 之内
        assert data[row_idx, col_idx] == 0, f"Training pixel ({row_idx}, {col_idx}) overlaps with holdout footprint!"
