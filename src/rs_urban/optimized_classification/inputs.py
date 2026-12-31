"""在训练前核对分类输入的网格、文件及波段定义。"""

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
    """按年份和像元边长定位文件，核对 22 个变量及有效掩膜的空间对应关系，返回 Inputs。"""
    if not isinstance(key, GridKey):
        if isinstance(key, tuple) and len(key) == 2:
            key = GridKey(int(key[0]), int(key[1]))
        else:
            raise TypeError(f"key must be a GridKey or 2-tuple (year, resolution_m), got {type(key)}")

    year = key.year
    res = key.resolution_m

    processed_dir = ctx.data / "processed" / "optimized_classification"
    grids_dir = processed_dir / "grids"
    grid_path = grids_dir / f"grid_{res}m.json"

    year_res_dir = processed_dir / str(year) / f"{res}m"
    features_path = year_res_dir / "features.tif"
    valid_mask_path = year_res_dir / "valid_features.tif"
    metadata_path = year_res_dir / "features.json"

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

    with open(grid_path, "r", encoding="utf-8") as f:
        grid_info: dict[str, Any] = json.load(f)

    for field in ("crs", "bounds", "resolution", "width", "height", "transform"):
        if field not in grid_info:
            raise ValueError(f"Missing required field '{field}' in grid specification: {grid_path}")

    expected_crs = str(grid_info["crs"])
    expected_width = int(grid_info["width"])
    expected_height = int(grid_info["height"])
    raw_tf = grid_info["transform"]
    if len(raw_tf) >= 6:
        expected_transform = rasterio.Affine.from_gdal(*raw_tf[:6])
    else:
        raise ValueError(f"Invalid transform in grid specification: {raw_tf}")
    expected_bounds = list(grid_info["bounds"])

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

    with rasterio.open(features_path) as src_feat:
        if src_feat.count != 22:
            if res == 15 and src_feat.count == 3:
                raise ValueError(
                    f"15m features raster has only 3 bands (RGB). Lacks required 22-dimensional feature handoff "
                    f"(expected 22 bands, found {src_feat.count})."
                )
            raise ValueError(
                f"Features raster {features_path} must have exactly 22 bands, found {src_feat.count} bands."
            )

        if src_feat.descriptions and any(src_feat.descriptions):
            if list(src_feat.descriptions) != list(FEATURE_NAMES):
                raise ValueError(
                    f"Band descriptions in {features_path} do not match expected order.\n"
                    f"Expected: {list(FEATURE_NAMES)}\n"
                    f"Actual:   {list(src_feat.descriptions)}"
                )

        if src_feat.dtypes[0] != "float32":
            raise ValueError(
                f"Features raster dtype must be float32, got '{src_feat.dtypes[0]}' at {features_path}"
            )
        if src_feat.nodata is None or not np.isclose(src_feat.nodata, -9999.0):
            raise ValueError(
                f"Features raster nodata value must be -9999.0, got {src_feat.nodata} at {features_path}"
            )

        if src_feat.crs is None or src_feat.crs.to_string() != expected_crs:
            raise ValueError(
                f"CRS mismatch in features raster {features_path}: "
                f"expected '{expected_crs}', got '{src_feat.crs}'"
            )

        if src_feat.width != expected_width or src_feat.height != expected_height:
            raise ValueError(
                f"Dimension mismatch in features raster {features_path}: "
                f"expected ({expected_width}, {expected_height}), "
                f"got ({src_feat.width}, {src_feat.height})"
            )

        if not np.allclose(list(src_feat.transform)[:6], list(expected_transform)[:6], atol=1e-4):
            raise ValueError(
                f"Grid misalignment / affine transform mismatch detected in {features_path}.\n"
                f"Expected transform: {expected_transform}\n"
                f"Actual transform:   {src_feat.transform}"
            )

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

            for _, window in src_mask.block_windows(1):
                mask_block = src_mask.read(1, window=window)
                # 只在掩膜允许分类的区域核对波段值，区外和缺测处保留填充编码。
                valid_idx = mask_block == 1
                if not np.any(valid_idx):
                    continue

                feat_block = src_feat.read(window=window)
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
