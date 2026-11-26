"""栅格输入与质量掩膜接入单元测试模块 (C02)。

依据 2026-11-10 优化分类并发开发计划 (C02 验证要求)：
1. 使用 make_case 验证三种规格网格 (1992, 30), (2021, 30), (2021, 15) 的读取与校验契约；
2. 验证网格空间错位探测（仿射变换平移 1 像元或边界错位）；
3. 验证波段数量与顺序不匹配报错（交换特征顺序、波段数不足）；
4. 验证 15m 缺少 22 维特征交接或仅为 RGB 时的精准报错；
5. 验证在 valid_mask == 1 的像元上存在 NaN/Inf/-9999 时抛出校验异常。
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

# 保证 GDAL_DATA 环境变量
if "GDAL_DATA" not in os.environ:
    _gdal_data = Path(sys.executable).parent / "Library" / "share" / "gdal"
    if _gdal_data.exists():
        os.environ["GDAL_DATA"] = str(_gdal_data)

import numpy as np
import pytest
import rasterio
from rasterio.transform import Affine

from rs_urban.contracts import ProjectContext
from rs_urban.optimized_classification.contracts import (
    FEATURE_NAMES,
    FEATURE_SCHEMA_ID,
    GridKey,
    Inputs,
)
from rs_urban.optimized_classification.inputs import load_inputs
from tests.optimized_classification.factory import TARGET_CRS, make_case

pytestmark = [
    pytest.mark.filterwarnings("ignore::PendingDeprecationWarning"),
    pytest.mark.filterwarnings("ignore::rasterio.errors.RasterioDeprecationWarning"),
]


@pytest.fixture
def case_ctx(tmp_path: Path) -> ProjectContext:
    """提供隔离的测试案例上下文。"""
    return make_case(tmp_path)


def test_load_inputs_success_three_keys(case_ctx: ProjectContext) -> None:
    """验证三种支持的网格规格均能正常加载并通过全部严格校验。"""
    keys = [GridKey(1992, 30), GridKey(2021, 30), GridKey(2021, 15)]

    for key in keys:
        inp = load_inputs(case_ctx, key)
        assert isinstance(inp, Inputs)
        assert inp.key == key
        assert inp.features.is_file()
        assert inp.valid_mask.is_file()
        assert inp.grid.is_file()
        assert inp.metadata.is_file()

        # 同时也支持直接传入元组形式
        inp_tuple = load_inputs(case_ctx, (key.year, key.resolution_m))
        assert inp_tuple.key == key


def test_load_inputs_unsupported_key(case_ctx: ProjectContext) -> None:
    """验证非法或未受支持的 GridKey 抛出异常。"""
    with pytest.raises(ValueError, match="Unsupported GridKey"):
        load_inputs(case_ctx, GridKey(1990, 30))  # type: ignore

    with pytest.raises(ValueError, match="Unsupported GridKey"):
        load_inputs(case_ctx, (2021, 10))

    with pytest.raises(ValueError, match="Unsupported GridKey"):
        load_inputs(case_ctx, (1992, 15))

    with pytest.raises(TypeError, match="key must be a GridKey"):
        load_inputs(case_ctx, "1992_30m")  # type: ignore


def test_grid_misalignment_detection(case_ctx: ProjectContext) -> None:
    """验证当特征栅格与网格规范产生仿射变换平移（错位一个像元）时准确报错。"""
    key = GridKey(2021, 30)
    feat_path = (
        case_ctx.data
        / "processed"
        / "optimized_classification"
        / "2021"
        / "30m"
        / "features.tif"
    )

    # 读取原有数据并将 transform 向东平移 30 米 (1 个像元)
    with rasterio.open(feat_path) as src:
        data = src.read()
        meta = src.meta.copy()
        desc = src.descriptions

    shifted_transform = meta["transform"] * Affine.translation(1, 0)
    meta["transform"] = shifted_transform

    with rasterio.open(feat_path, "w", **meta) as dst:
        dst.write(data)
        dst.descriptions = desc

    # 尝试加载应检测到空间错位
    with pytest.raises(ValueError, match="Grid misalignment / affine transform mismatch"):
        load_inputs(case_ctx, key)


def test_band_order_and_count_mismatch(case_ctx: ProjectContext) -> None:
    """验证特征元数据或栅格波段顺序/数量不匹配时抛出明确异常。"""
    key = GridKey(2021, 30)
    meta_path = (
        case_ctx.data
        / "processed"
        / "optimized_classification"
        / "2021"
        / "30m"
        / "features.json"
    )
    feat_path = (
        case_ctx.data
        / "processed"
        / "optimized_classification"
        / "2021"
        / "30m"
        / "features.tif"
    )

    # 1. 测试 features.json 特征顺序交换（交换 blue 与 green）
    with open(meta_path, "r", encoding="utf-8") as f:
        meta_content = json.load(f)

    meta_swapped = dict(meta_content)
    names = list(meta_swapped["feature_names"])
    names[0], names[1] = names[1], names[0]
    meta_swapped["feature_names"] = names

    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(meta_swapped, f)

    with pytest.raises(ValueError, match="Feature names .* do not match the expected 22-dimensional feature order"):
        load_inputs(case_ctx, key)

    # 恢复原元数据
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(meta_content, f)

    # 2. 测试 features.json schema_id 错误
    meta_wrong_schema = dict(meta_content)
    meta_wrong_schema["feature_schema_id"] = "wrong_schema_v2"
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(meta_wrong_schema, f)

    with pytest.raises(ValueError, match="Invalid feature schema id"):
        load_inputs(case_ctx, key)

    # 恢复原元数据
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(meta_content, f)

    # 3. 测试 features.tif 波段数不足 (例如 21 波段)
    with rasterio.open(feat_path) as src:
        data = src.read()[:21]
        meta = src.meta.copy()

    meta["count"] = 21
    with rasterio.open(feat_path, "w", **meta) as dst:
        dst.write(data)

    with pytest.raises(ValueError, match="must have exactly 22 bands"):
        load_inputs(case_ctx, key)


def test_15m_missing_features_and_rgb_only_error(case_ctx: ProjectContext) -> None:
    """验证 15m 缺少 22 维特征交接文件，或仅有首版 3 波段 RGB 文件时的精准报错。"""
    key_15m = GridKey(2021, 15)
    feat_15m_path = (
        case_ctx.data
        / "processed"
        / "optimized_classification"
        / "2021"
        / "15m"
        / "features.tif"
    )

    # 1. 模拟 15m 仅有首版 3 波段 RGB 融合图的情形
    with rasterio.open(feat_15m_path) as src:
        rgb_data = src.read()[:3]
        meta = src.meta.copy()

    meta["count"] = 3
    with rasterio.open(feat_15m_path, "w", **meta) as dst:
        dst.write(rgb_data)
        dst.descriptions = ("red", "green", "blue")

    with pytest.raises(ValueError, match="15m features raster has only 3 bands.*Lacks required 22-dimensional feature handoff"):
        load_inputs(case_ctx, key_15m)

    # 2. 模拟 15m 缺少 features.tif 物理交接文件的情形
    feat_15m_path.unlink()
    with pytest.raises(FileNotFoundError, match="15m grid lacks 22-dimensional feature handoff"):
        load_inputs(case_ctx, key_15m)


def test_valid_pixels_nonfinite_or_nodata_detection(case_ctx: ProjectContext) -> None:
    """验证在 valid_mask == 1 的有效像元上出现 NaN 或 -9999.0 时准确触发校验拒绝。"""
    key = GridKey(1992, 30)
    feat_path = (
        case_ctx.data
        / "processed"
        / "optimized_classification"
        / "1992"
        / "30m"
        / "features.tif"
    )

    with rasterio.open(feat_path) as src:
        data = src.read()
        meta = src.meta.copy()
        desc = src.descriptions

    # 在有效区域 (行 6, 列 6) 的第 1 波段 (blue) 注入 NaN
    data[0, 6, 6] = np.nan

    with rasterio.open(feat_path, "w", **meta) as dst:
        dst.write(data)
        dst.descriptions = desc

    with pytest.raises(ValueError, match="Non-finite value.*detected in band 1"):
        load_inputs(case_ctx, key)

    # 将其置为 -9999.0 (NoData 出现在有效掩膜像元上)
    data[0, 6, 6] = -9999.0
    with rasterio.open(feat_path, "w", **meta) as dst:
        dst.write(data)
        dst.descriptions = desc

    with pytest.raises(ValueError, match="NoData \\(-9999.0\\) value detected in band 1"):
        load_inputs(case_ctx, key)
