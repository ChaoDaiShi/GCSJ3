"""将遥感影像分成超像素，分别生成用于全景制图和监督训练的对象表。"""

from __future__ import annotations

import json
import os
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

if "GDAL_DATA" not in os.environ:
    _conda_gdal_data = Path(sys.executable).parent / "Library" / "share" / "gdal"
    if _conda_gdal_data.exists():
        os.environ["GDAL_DATA"] = str(_conda_gdal_data)

import numpy as np
import pandas as pd
import rasterio
from skimage.measure import label
from skimage.segmentation import slic

from rs_urban.contracts import ProjectContext
from rs_urban.optimized_classification.contracts import (
    CLASS_ORDER,
    FEATURE_NAMES,
    FEATURE_SCHEMA_ID,
    Inputs,
    ObjectFiles,
    SampleFiles,
)


def segment_scene(image, valid, pixels_per_object, compactness, *, tile_size, halo):
    """在重叠窗口内聚类，裁出核心区后给连通对象分配全图唯一编号。
    image 按行、列、通道排列，valid 标记参与聚类的像元。pixels_per_object
    用于估计聚类中心数，compactness 控制空间规则性。tile_size 和 halo
    分别表示核心边长和单侧外扩宽度，单位为像元。

    返回与掩膜同形的编号图，背景为 0。对象覆盖与有效区不一致时抛出 ValueError。
    """
    height, width = valid.shape
    segments = np.zeros((height, width), dtype=np.uint32)
    next_id = 0
    for top in range(0, height, tile_size):
        for left in range(0, width, tile_size):
            bottom, right = min(top + tile_size, height), min(left + tile_size, width)
            core = (slice(top, bottom), slice(left, right))
            if not valid[core].any():
                continue
            y, x = max(top - halo, 0), max(left - halo, 0)
            window = (slice(y, bottom + halo), slice(x, right + halo))
            window_valid = valid[window]
            # 外扩区域也要分配聚类中心，因此按整个窗口的有效面积估算对象数量。
            count = max(1, round(np.count_nonzero(window_valid) / pixels_per_object))
            if count == 1:
                window_labels = window_valid
            else:
                # 位置与近红外、红光、绿光共同决定聚类归属。输出编号没有地类含义。
                window_labels = slic(
                    image[window], n_segments=count, compactness=compactness,
                    start_label=1, convert2lab=False, enforce_connectivity=True,
                    mask=None if window_valid.all() else window_valid,
                )
            # 外圈仅提供边界上下文。跨块的同一地物在两侧仍可能得到不同编号。
            core_labels = window_labels[top-y:bottom-y, left-x:right-x]
            # 裁剪可能切断同号区域。按四邻域重新标号，避免分离的区域共享一行特征。
            connected = label(np.where(valid[core], core_labels, 0), background=0, connectivity=1)
            segments[core] = np.where(connected > 0, connected + next_id, 0)
            next_id += int(connected.max())
    if not np.array_equal(segments > 0, valid):
        raise ValueError('SLIC object coverage differs from the valid pixel mask')
    return segments


def build_objects(
    ctx: ProjectContext,
    inputs: Inputs,
    samples: SampleFiles,
    out_dir: Path,
) -> ObjectFiles:
    """为每个有效对象计算 22 列均值，再从中挑选有明确训练标签的对象。
    全景特征表保留未标注对象。训练表要求对象只接触一个训练组和一种
    训练地类，且与留出足迹分离。返回编号图及两份表的路径。
    """
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    with rasterio.open(inputs.valid_mask) as vm_src:
        valid_mask = vm_src.read(1)
        height = vm_src.height
        width = vm_src.width
        crs = vm_src.crs
        transform = vm_src.transform

    mask_bool = valid_mask == 1
    valid_pixel_count = int(np.count_nonzero(mask_bool))

    nir_band = FEATURE_NAMES.index("nir") + 1
    red_band = FEATURE_NAMES.index("red") + 1
    green_band = FEATURE_NAMES.index("green") + 1

    with rasterio.open(inputs.features) as feat_src:
        nir = feat_src.read(nir_band).astype(np.float32)
        red = feat_src.read(red_band).astype(np.float32)
        green = feat_src.read(green_band).astype(np.float32)
        all_features = feat_src.read().astype(np.float32)

    slic_img = np.stack([nir, red, green], axis=-1)
    slic_img[~mask_bool] = 0.0

    slic_cfg = ctx.config.get("segmentation", {}).get("slic", {})
    target_area_m2 = float(slic_cfg.get("target_segment_area_m2", 5400.0))
    compactness = float(slic_cfg.get("compactness", 15.0))

    pixel_area_m2 = float(inputs.key.resolution_m**2)
    valid_area_m2 = float(valid_pixel_count * pixel_area_m2)
    n_segments = max(1, round(valid_area_m2 / target_area_m2))

    tile_size = int(slic_cfg.get('tile_size_pixels', 0))
    halo = int(slic_cfg.get('tile_halo_pixels', 0))
    if tile_size:
        segments = segment_scene(slic_img, mask_bool, target_area_m2 / pixel_area_m2,
                                 compactness, tile_size=tile_size, halo=halo)
    elif valid_pixel_count > 0:
        segments_raw = slic(
            slic_img,
            n_segments=n_segments,
            compactness=compactness,
            start_label=1,
            convert2lab=False,
            enforce_connectivity=True,
            mask=mask_bool,
        )
        segments = segments_raw.astype(np.uint32)
        segments[~mask_bool] = 0
    else:
        segments = np.zeros((height, width), dtype=np.uint32)

    segments_path = out_dir / "segments.tif"
    seg_profile = {
        "driver": "GTiff",
        "height": height,
        "width": width,
        "count": 1,
        "dtype": rasterio.uint32,
        "crs": crs,
        "transform": transform,
        "nodata": 0,
    }
    with rasterio.open(segments_path, "w", **seg_profile) as dst:
        dst.write(segments, 1)

    valid_seg_ids = np.unique(segments[mask_bool])
    valid_seg_ids = valid_seg_ids[valid_seg_ids > 0]
    valid_seg_ids.sort()

    seg_features_dict: dict[int, dict[str, Any]] = {}
    if len(valid_seg_ids) > 0:
        seg_valid = segments[mask_bool]
        # 同一编号的像元共用分母。以编号为下标累加各波段后即可逐对象求均值。
        pixel_counts = np.bincount(seg_valid)

        feat_means: dict[str, np.ndarray] = {}
        for b_idx, feat_name in enumerate(FEATURE_NAMES):
            feat_b = all_features[b_idx][mask_bool]
            feat_sums = np.bincount(seg_valid, weights=feat_b)
            feat_means[feat_name] = feat_sums[valid_seg_ids] / pixel_counts[valid_seg_ids]

        counts_for_ids = pixel_counts[valid_seg_ids]
        for idx, sid in enumerate(valid_seg_ids):
            row_data: dict[str, Any] = {
                "segment_id": int(sid),
                "valid_pixel_count": int(counts_for_ids[idx]),
            }
            for feat_name in FEATURE_NAMES:
                row_data[feat_name] = float(feat_means[feat_name][idx])
            seg_features_dict[int(sid)] = row_data

    feat_columns = ["segment_id", "valid_pixel_count"] + list(FEATURE_NAMES)
    if seg_features_dict:
        obj_feat_df = pd.DataFrame(list(seg_features_dict.values()), columns=feat_columns)
    else:
        obj_feat_df = pd.DataFrame(columns=feat_columns)

    obj_features_path = out_dir / "object_features.csv"
    obj_feat_df.to_csv(obj_features_path, index=False, encoding="utf-8")

    with rasterio.open(samples.holdout_mask) as hm_src:
        holdout_mask = hm_src.read(1)
    # 只要一个像元与留出区相交，整个对象都不能参与训练。
    holdout_seg_ids = set(np.unique(segments[holdout_mask == 1]))
    holdout_seg_ids.discard(0)

    train_df = pd.read_csv(samples.train_csv)
    seg_to_train_pixels: dict[int, list[tuple[str, int]]] = defaultdict(list)
    if not train_df.empty:
        rows = train_df["row"].to_numpy(dtype=int)
        cols = train_df["col"].to_numpy(dtype=int)
        pixel_segs = segments[rows, cols]
        groups = train_df["group_id"].tolist()
        classes = train_df["class_id"].astype(int).tolist()

        for sid, grp, cls in zip(pixel_segs, groups, classes):
            if sid > 0:
                seg_to_train_pixels[int(sid)].append((grp, cls))

    train_object_rows: list[dict[str, Any]] = []
    mixed_excluded_count = 0
    holdout_excluded_train_count = 0

    train_columns = ["segment_id", "group_id", "class_id", "valid_pixel_count"] + list(FEATURE_NAMES)

    for sid, pixel_list in seg_to_train_pixels.items():
        if sid in holdout_seg_ids:
            holdout_excluded_train_count += 1
            continue

        # 混合地类没有唯一监督答案，跨组对象也没有唯一验证折，两种情况均排除。
        distinct_groups = {p[0] for p in pixel_list}
        distinct_classes = {p[1] for p in pixel_list}

        if len(distinct_groups) > 1 or len(distinct_classes) > 1:
            mixed_excluded_count += 1
            continue

        grp_id = next(iter(distinct_groups))
        cls_id = next(iter(distinct_classes))

        if sid in seg_features_dict:
            rec = {
                "segment_id": sid,
                "group_id": grp_id,
                "class_id": cls_id,
                "valid_pixel_count": seg_features_dict[sid]["valid_pixel_count"],
            }
            for f in FEATURE_NAMES:
                rec[f] = seg_features_dict[sid][f]
            train_object_rows.append(rec)

    train_object_rows.sort(key=lambda r: r["segment_id"])
    if train_object_rows:
        train_objects_df = pd.DataFrame(train_object_rows, columns=train_columns)
    else:
        train_objects_df = pd.DataFrame(columns=train_columns)

    train_objects_path = out_dir / "train_objects.csv"
    train_objects_df.to_csv(train_objects_path, index=False, encoding="utf-8")

    class_counts = defaultdict(int)
    group_counts = defaultdict(int)
    for r in train_object_rows:
        class_counts[r["class_id"]] += 1
        group_counts[r["group_id"]] += 1

    counts_arr = (
        np.array([seg_features_dict[sid]["valid_pixel_count"] for sid in valid_seg_ids])
        if len(valid_seg_ids) > 0
        else np.array([])
    )

    stats: dict[str, Any] = {
        "grid_id": f"grid_{inputs.key.resolution_m}m",
        "year": inputs.key.year,
        "resolution_m": inputs.key.resolution_m,
        "feature_schema_id": FEATURE_SCHEMA_ID,
        "total_pixels": int(height * width),
        "valid_pixels": int(valid_pixel_count),
        "valid_pixel_area_m2": float(valid_area_m2),
        "target_segment_area_m2": float(target_area_m2),
        "n_segments_planned": int(n_segments),
        "tile_size_pixels": tile_size or None,
        "tile_halo_pixels": halo if tile_size else None,
        "total_valid_segments": int(len(valid_seg_ids)),
        "mean_pixels_per_segment": float(np.mean(counts_arr)) if len(counts_arr) > 0 else 0.0,
        "mean_area_per_segment_m2": float(np.mean(counts_arr) * pixel_area_m2) if len(counts_arr) > 0 else 0.0,
        "holdout_touching_segments_count": int(len(holdout_seg_ids & set(valid_seg_ids))),
        "holdout_excluded_train_candidate_count": int(holdout_excluded_train_count),
        "mixed_excluded_segments_count": int(mixed_excluded_count),
        "train_segments_count": int(len(train_object_rows)),
        "train_segments_by_class": {str(c): int(class_counts[c]) for c in CLASS_ORDER},
        "train_segments_by_group": {str(g): int(cnt) for g, cnt in sorted(group_counts.items())},
    }

    stats_path = out_dir / "object_stats.json"
    with open(stats_path, "w", encoding="utf-8") as f:
        json.dump(stats, f, indent=2, ensure_ascii=False)

    return ObjectFiles(
        segments=segments_path,
        features_csv=obj_features_path,
        train_csv=train_objects_path,
    )
