"""栅格输入与质量掩膜接入模块 (C02)。

依据 2026-11-10 优化分类并发开发计划 (C02 规范)：
1. 实现 `load_inputs(ctx: ProjectContext, key: GridKey) -> Inputs`；
2. 校验 key 属于三个合法组合：(1992, 30), (2021, 30), (2021, 15)；
3. 读取并校验 features.tif (22 波段 Float32, NoData -9999.0)；
4. 读取并校验 valid_features.tif (Byte, 1=有效, 0=区内缺测, 255=区外, NoData 255)；
5. 读取并核对 grid_{res}m.json (CRS、范围、分辨率、宽高、仿射变换)；
6. 读取并核对 features.json (schema_id="xindu_f22_v1" 及 22 维波段名称与顺序)；
7. 严格核对 CRS、仿射变换、尺寸一致性；
8. 逐块校验在 valid_mask == 1 的像元上，所有 22 个波段必须是有限数值（非 NaN、非 Inf、非 -9999.0）；
9. 若 15m 缺少 22 维特征交接（文件缺失或仅有首版 RGB 3波段）则抛出明确错误。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import rasterio

from rs_urban.contracts import ProjectContext
from rs_urban.optimized_classification.contracts import (
    FEATURE_NAMES,
    FEATURE_SCHEMA_ID,
    GridKey,
    Inputs,
)


def load_inputs(ctx: ProjectContext, key: GridKey | tuple[int, int]) -> Inputs:
    """按 GridKey 规范读取并严格校验上游交接的 22 维特征栅格、有效掩膜、网格规格与元数据。

    Args:
        ctx (ProjectContext): 项目运行上下文环境。
        key (GridKey | tuple[int, int]): 年份与分辨率网格规格键，必须属于支持的三种规格之一：
            - (1992, 30)
            - (2021, 30)
            - (2021, 15)

    Returns:
        Inputs: 校验通过的特征、掩膜、网格和元数据文件路径契约容器。

    Raises:
        TypeError: 当 key 不是 GridKey 或 2 元组时抛出。
        ValueError: 当 key 不受支持、网格错位、波段数量/顺序不匹配、或有效像元存在无效数值时抛出。
        FileNotFoundError: 当任一交接文件缺失时抛出。
    """
    # 1. 规格键类型与取值范围校验
    if not isinstance(key, GridKey):
        if isinstance(key, tuple) and len(key) == 2:
            key = GridKey(int(key[0]), int(key[1]))
        else:
            raise TypeError(f"key must be a GridKey or 2-tuple (year, resolution_m), got {type(key)}")

    year = key.year
    res = key.resolution_m

    # 2. 构造标准交接文件路径
    processed_dir = ctx.data / "processed" / "optimized_classification"
    grids_dir = processed_dir / "grids"
    grid_path = grids_dir / f"grid_{res}m.json"

    year_res_dir = processed_dir / str(year) / f"{res}m"
    features_path = year_res_dir / "features.tif"
    valid_mask_path = year_res_dir / "valid_features.tif"
    metadata_path = year_res_dir / "features.json"

    # 3. 检查文件物理存在性（特别针对 15m 缺少 22 维特征交接提供精准报错）
    if res == 15 and not features_path.is_file():
        raise FileNotFoundError(
            f"15m grid lacks 22-dimensional feature handoff: '{features_path}' does not exist. "
            f"Only RGB fusion product cannot be used for 15m classification."
        )

    if not features_path.is_file():
        raise FileNotFoundError(f"Features raster not found: {features_path}")

    if not valid_mask_path.is_file():
        raise FileNotFoundError(f"Valid mask raster not found: {valid_mask_path}")

    if not grid_path.is_file():
        raise FileNotFoundError(f"Grid specification JSON not found: {grid_path}")

    if not metadata_path.is_file():
        raise FileNotFoundError(f"Features metadata JSON not found: {metadata_path}")

    # 4. 解析并校验 grid_{res}m.json
    with open(grid_path, "r", encoding="utf-8") as f:
        grid_info: dict[str, Any] = json.load(f)

    for field in ("crs", "bounds", "resolution", "width", "height", "transform"):
        if field not in grid_info:
            raise ValueError(f"Missing required field '{field}' in grid specification: {grid_path}")

    # crs 定义坐标参照，resolution 为像元边长，bounds 为投影边界，width/height 为列数/行数。
    # transform 将行列位置映射到 CRS 平面坐标。只对比栅格分辨率无法确认像元对齐。
    expected_crs = str(grid_info["crs"])
    expected_width = int(grid_info["width"])
    expected_height = int(grid_info["height"])
    raw_tf = grid_info["transform"]
    if len(raw_tf) >= 6:
        # grid.json 沿用 GDAL 6 参数元组 [c, a, b, f, d, e]
        expected_transform = rasterio.Affine.from_gdal(*raw_tf[:6])
    else:
        raise ValueError(f"Invalid transform in grid specification: {raw_tf}")
    expected_bounds = list(grid_info["bounds"])

    # 5. 解析并校验 features.json 元数据
    with open(metadata_path, "r", encoding="utf-8") as f:
        meta_info: dict[str, Any] = json.load(f)

    actual_schema_id = meta_info.get("feature_schema_id") or meta_info.get("schema_id")
    if actual_schema_id != FEATURE_SCHEMA_ID:
        raise ValueError(
            f"Invalid feature schema id '{actual_schema_id}' in {metadata_path}. "
            f"Expected schema id is '{FEATURE_SCHEMA_ID}'."
        )

    actual_names = meta_info.get("feature_names")
    if actual_names is None or list(actual_names) != list(FEATURE_NAMES):
        raise ValueError(
            f"Feature names in {metadata_path} do not match the expected 22-dimensional feature order.\n"
            f"Expected: {list(FEATURE_NAMES)}\n"
            f"Actual:   {actual_names}"
        )

    # 6. 读取并严格校验 features.tif
    with rasterio.open(features_path) as src_feat:
        # 波段数量核查（针对 15m 仅有 3 波段 RGB 的情况提供精准诊断）
        if src_feat.count != 22:
            if res == 15 and src_feat.count == 3:
                raise ValueError(
                    f"15m features raster has only 3 bands (RGB). Lacks required 22-dimensional feature handoff "
                    f"(expected 22 bands, found {src_feat.count})."
                )
            raise ValueError(
                f"Features raster {features_path} must have exactly 22 bands, found {src_feat.count} bands."
            )

        # 波段描述与顺序核查
        if src_feat.descriptions and any(src_feat.descriptions):
            if list(src_feat.descriptions) != list(FEATURE_NAMES):
                raise ValueError(
                    f"Band descriptions in {features_path} do not match expected order.\n"
                    f"Expected: {list(FEATURE_NAMES)}\n"
                    f"Actual:   {list(src_feat.descriptions)}"
                )

        # 数据类型与 NoData 校验
        if src_feat.dtypes[0] != "float32":
            raise ValueError(
                f"Features raster dtype must be float32, got '{src_feat.dtypes[0]}' at {features_path}"
            )
        if src_feat.nodata is None or not np.isclose(src_feat.nodata, -9999.0):
            raise ValueError(
                f"Features raster nodata value must be -9999.0, got {src_feat.nodata} at {features_path}"
            )

        # 空间投影 CRS 校验
        if src_feat.crs is None or src_feat.crs.to_string() != expected_crs:
            raise ValueError(
                f"CRS mismatch in features raster {features_path}: "
                f"expected '{expected_crs}', got '{src_feat.crs}'"
            )

        # 栅格尺寸 (width, height) 校验
        if src_feat.width != expected_width or src_feat.height != expected_height:
            raise ValueError(
                f"Dimension mismatch in features raster {features_path}: "
                f"expected ({expected_width}, {expected_height}), "
                f"got ({src_feat.width}, {src_feat.height})"
            )

        # 仿射变换与空间错位探测
        if not np.allclose(list(src_feat.transform)[:6], list(expected_transform)[:6], atol=1e-4):
            raise ValueError(
                f"Grid misalignment / affine transform mismatch detected in {features_path}.\n"
                f"Expected transform: {expected_transform}\n"
                f"Actual transform:   {src_feat.transform}"
            )

        # 四至范围校验
        actual_bounds = [
            src_feat.bounds.left,
            src_feat.bounds.bottom,
            src_feat.bounds.right,
            src_feat.bounds.top,
        ]
        if not np.allclose(actual_bounds, expected_bounds, atol=1e-4):
            raise ValueError(
                f"Bounds mismatch in features raster {features_path}: "
                f"expected {expected_bounds}, got {actual_bounds}"
            )

        # 7. 读取并严格校验 valid_features.tif
        with rasterio.open(valid_mask_path) as src_mask:
            if src_mask.count != 1:
                raise ValueError(
                    f"Valid mask raster must have exactly 1 band, found {src_mask.count} at {valid_mask_path}"
                )
            if src_mask.dtypes[0] != "uint8":
                raise ValueError(
                    f"Valid mask raster dtype must be uint8 (Byte), got '{src_mask.dtypes[0]}' at {valid_mask_path}"
                )
            if src_mask.nodata is None or src_mask.nodata != 255:
                raise ValueError(
                    f"Valid mask raster nodata value must be 255, got {src_mask.nodata} at {valid_mask_path}"
                )
            if src_mask.crs is None or src_mask.crs.to_string() != expected_crs:
                raise ValueError(
                    f"CRS mismatch in valid mask raster {valid_mask_path}: "
                    f"expected '{expected_crs}', got '{src_mask.crs}'"
                )
            if src_mask.width != expected_width or src_mask.height != expected_height:
                raise ValueError(
                    f"Dimension mismatch in valid mask raster {valid_mask_path}: "
                    f"expected ({expected_width}, {expected_height}), "
                    f"got ({src_mask.width}, {src_mask.height})"
                )
            if not np.allclose(list(src_mask.transform)[:6], list(expected_transform)[:6], atol=1e-4):
                raise ValueError(
                    f"Affine transform mismatch between valid mask and grid specification in {valid_mask_path}."
                )

            # 8. 逐块统计 valid_mask == 1 的像元，校验全部 22 波段必须为有限数值
            for _, window in src_mask.block_windows(1):
                mask_block = src_mask.read(1, window=window)
                valid_idx = mask_block == 1
                if not np.any(valid_idx):
                    continue

                feat_block = src_feat.read(window=window)  # shape: (22, win_h, win_w)
                for b_idx in range(22):
                    band_vals = feat_block[b_idx][valid_idx]
                    if not np.all(np.isfinite(band_vals)):
                        raise ValueError(
                            f"Non-finite value (NaN/Inf) detected in band {b_idx + 1} ({FEATURE_NAMES[b_idx]}) "
                            f"at valid pixel location (mask==1) in {features_path} within window {window}"
                        )
                    if np.any(band_vals == -9999.0):
                        raise ValueError(
                            f"NoData (-9999.0) value detected in band {b_idx + 1} ({FEATURE_NAMES[b_idx]}) "
                            f"at valid pixel location (mask==1) in {features_path} within window {window}"
                        )

    return Inputs(
        key=key,
        features=features_path,
        valid_mask=valid_mask_path,
        grid=grid_path,
        metadata=metadata_path,
    )
