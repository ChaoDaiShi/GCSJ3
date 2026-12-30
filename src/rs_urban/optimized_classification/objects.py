"""新都区四类优化分类 SLIC 超像素分割与对象特征构建模块 (C04)。

优化分类 (C04 契约要求)：
1. 仅在有效像元掩膜 valid_mask == 1 区域内执行 SLIC 超像素分割；
2. 基于 NIR / Red / Green 通道运行 SLIC 分割，紧凑度 compactness=15.0，start_label=1；
3. 目标超像素平均面积为 5400 m²，自适应设定分割段数；
4. 掩膜无效位置对象 ID 记为 0，写出 UInt32 单波段 segments.tif；
5. 按对象 ID 汇总有效像元数与 22 维特征均值，写出全景对象特征表 object_features.csv；
6. 严格执行样本空间隔离与纯度核验：
   - 接触 holdout_mask == 1 足迹的对象一律排除；
   - 跨空间组 (group_id) 或混合类别 (class_id) 的对象一律排除；
   - 纯净且无留出接触的对象与 22 维特征连接后写出 train_objects.csv；
7. 输出超像素分割与样本筛选统计元数据 object_stats.json。
"""

from __future__ import annotations

import json
import os
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

# 确保 GDAL/PROJ 环境变量在 Windows 环境下就绪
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
    """在带外扩边缘的窗口中运行 SLIC，仅回写各核心区的连通对象。

    Args:
        image: 按行、列、通道排列的影像。
        valid: 与影像对齐的二维有效掩膜。
        pixels_per_object: 目标对象面积折算的像元数。
        compactness: 空间规则性相对于光谱相似性的权重。
        tile_size: 核心区边长，单位为像元。
        halo: 每侧参与分割的外扩宽度，单位为像元。

    Returns:
        与掩膜同形的对象编号栅格。背景为 0，相邻核心区之间不合并对象。

    Raises:
        ValueError: 对象覆盖范围与有效掩膜不一致。"""
    # image 的轴为行、列、通道，通道顺序为近红外、红光、绿光。valid 与图像逐像元对齐。
    # pixels_per_object 是目标对象面积折合的像元数。compactness 越大，超像素形状越规整。
    # tile_size 是分块核心边长，halo 是四周参与分割的额外像元宽度。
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
            # 以扩展窗口内的有效面积估算对象数。边缘参与聚类，写回时仅保留中心区。
            count = max(1, round(np.count_nonzero(window_valid) / pixels_per_object))
            if count == 1:
                window_labels = window_valid
            else:
                window_labels = slic(
                    image[window], n_segments=count, compactness=compactness,
                    start_label=1, convert2lab=False, enforce_connectivity=True,
                    mask=None if window_valid.all() else window_valid,
                )
            core_labels = window_labels[top-y:bottom-y, left-x:right-x]
            # 只写核心块。用四邻域重新编号，确保裁后分离的同号区域形成各自的对象。
            # next_id 把各块的局部编号转换成全图唯一 ID，0 继续表示无效位置。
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
    """构建 SLIC 超像素分割栅格与 22 维对象级特征表，并执行训练对象隔离筛选。

    Args:
        ctx (ProjectContext): 项目运行上下文，提供配置信息。
        inputs (Inputs): 上游交付的特征与掩膜栅格契约容器。
        samples (SampleFiles): 样本文件容器，含 train_pixels.csv 与 holdout_mask.tif。
        out_dir (Path): 成果输出目录 (R/K/objects/)。

    Returns:
        ObjectFiles: 包含 segments.tif, object_features.csv 和 train_objects.csv 的容器。
    """
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. 读取有效像元掩膜 valid_features.tif (1=有效, 0=区内缺测, 255=区外)
    with rasterio.open(inputs.valid_mask) as vm_src:
        valid_mask = vm_src.read(1)
        height = vm_src.height
        width = vm_src.width
        crs = vm_src.crs
        transform = vm_src.transform

    mask_bool = valid_mask == 1
    valid_pixel_count = int(np.count_nonzero(mask_bool))

    # 2. 读取特征栅格中的假彩色通道 (NIR / Red / Green)
    # 按照 FEATURE_NAMES 索引：nir=4, red=3, green=2 (1-based)
    nir_band = FEATURE_NAMES.index("nir") + 1
    red_band = FEATURE_NAMES.index("red") + 1
    green_band = FEATURE_NAMES.index("green") + 1

    with rasterio.open(inputs.features) as feat_src:
        nir = feat_src.read(nir_band).astype(np.float32)
        red = feat_src.read(red_band).astype(np.float32)
        green = feat_src.read(green_band).astype(np.float32)
        all_features = feat_src.read().astype(np.float32)  # shape: (22, height, width)

    # 组装 3 通道图像 (height, width, 3)，将无效像元归零避免干扰分割
    slic_img = np.stack([nir, red, green], axis=-1)
    slic_img[~mask_bool] = 0.0

    # 3. 计算超像素目标段数并执行 SLIC 分割
    # 目标对象面积 5400 m²，n_segments = max(1, round(有效像元面积 / 5400))
    slic_cfg = ctx.config.get("segmentation", {}).get("slic", {})
    target_area_m2 = float(slic_cfg.get("target_segment_area_m2", 5400.0))
    compactness = float(slic_cfg.get("compactness", 15.0))

    pixel_area_m2 = float(inputs.key.resolution_m**2)
    valid_area_m2 = float(valid_pixel_count * pixel_area_m2)
    n_segments = max(1, round(valid_area_m2 / target_area_m2))

    tile_size = int(slic_cfg.get('tile_size_pixels', 0))
    halo = int(slic_cfg.get('tile_halo_pixels', 0))
    # 分块由配置显式开启。未设置块大小时，整景只调用一次 SLIC。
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

    # 4. 写出 UInt32 单波段 segments.tif (NoData=0)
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

    # 5. 汇总有效像元数与 22 维特征均值，写出 object_features.csv
    # 表头: segment_id, valid_pixel_count, blue, green, ... (22 个特征)
    valid_seg_ids = np.unique(segments[mask_bool])
    valid_seg_ids = valid_seg_ids[valid_seg_ids > 0]
    valid_seg_ids.sort()

    seg_features_dict: dict[int, dict[str, Any]] = {}
    if len(valid_seg_ids) > 0:
        seg_valid = segments[mask_bool]
        # 以对象编号为下标计数，再按同一编号累加每个波段。和除以像元数得到对象均值。
        pixel_counts = np.bincount(seg_valid)

        # 逐特征波段向量化累加并求均值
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

    # 构建并写出 object_features.csv
    feat_columns = ["segment_id", "valid_pixel_count"] + list(FEATURE_NAMES)
    if seg_features_dict:
        obj_feat_df = pd.DataFrame(list(seg_features_dict.values()), columns=feat_columns)
    else:
        obj_feat_df = pd.DataFrame(columns=feat_columns)

    obj_features_path = out_dir / "object_features.csv"
    obj_feat_df.to_csv(obj_features_path, index=False, encoding="utf-8")

    # 6. 样本关联与隔离检查
    # (a) 检查接触 holdout_mask == 1 的超像素
    with rasterio.open(samples.holdout_mask) as hm_src:
        holdout_mask = hm_src.read(1)
    holdout_seg_ids = set(np.unique(segments[holdout_mask == 1]))
    holdout_seg_ids.discard(0)  # 剔除无效背景

    # (b) 检查与 samples.train_csv 相交的超像素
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

    # 严格排除规则：
    # 1. 任何接触留出足迹的对象严格排除在训练表外；
    # 2. 一个对象必须只包含同一 group_id 且同一 class_id 的训练像元；跨组或混合类别对象严格排除。
    train_object_rows: list[dict[str, Any]] = []
    mixed_excluded_count = 0
    holdout_excluded_train_count = 0

    train_columns = ["segment_id", "group_id", "class_id", "valid_pixel_count"] + list(FEATURE_NAMES)
    # segment_id 关联对象栅格，group_id 约束验证折分配，class_id 是监督标签。
    # valid_pixel_count 是整个对象的有效像元数。其余字段是对象内各波段的均值。

    for sid, pixel_list in seg_to_train_pixels.items():
        if sid in holdout_seg_ids:
            holdout_excluded_train_count += 1
            continue

        distinct_groups = {p[0] for p in pixel_list}
        distinct_classes = {p[1] for p in pixel_list}

        if len(distinct_groups) > 1 or len(distinct_classes) > 1:
            mixed_excluded_count += 1
            continue

        # 满足纯净性与空间隔离要求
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

    # 7. 统计汇总并输出 object_stats.json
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
        # grid_id、year、resolution_m 与 feature_schema_id 标识分割所用网格和特征版本。
        "grid_id": f"grid_{inputs.key.resolution_m}m",
        "year": inputs.key.year,
        "resolution_m": inputs.key.resolution_m,
        "feature_schema_id": FEATURE_SCHEMA_ID,
        "total_pixels": int(height * width),
        "valid_pixels": int(valid_pixel_count),
        "valid_pixel_area_m2": float(valid_area_m2),
        "target_segment_area_m2": float(target_area_m2),
        # 计划对象数是按目标面积估算的全图参考值。实际数量由连通性、掩膜和分块共同决定。
        "n_segments_planned": int(n_segments),
        "tile_size_pixels": tile_size or None,
        "tile_halo_pixels": halo if tile_size else None,
        "total_valid_segments": int(len(valid_seg_ids)),
        "mean_pixels_per_segment": float(np.mean(counts_arr)) if len(counts_arr) > 0 else 0.0,
        "mean_area_per_segment_m2": float(np.mean(counts_arr) * pixel_area_m2) if len(counts_arr) > 0 else 0.0,
        # 接触留出统计面向全部对象，排除计数只针对进入过训练候选表的对象。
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
