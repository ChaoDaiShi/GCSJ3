"""固定空间组的训练与留出归属，再将人工地块映射到各分辨率网格。"""

from __future__ import annotations

import csv
import json
from collections import Counter
from pathlib import Path
from typing import Any

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
import rasterio.features
import rasterio.windows

from rs_urban.contracts import ProjectContext
from rs_urban.optimized_classification.contracts import (
    CLASS_ORDER,
    GridKey,
    Inputs,
    SampleFiles,
)


def freeze_split(ctx: ProjectContext, run_id: str, seed: int = 42) -> Path:
    """汇总两期标注，按组内主类分层划分空间组，保存可供不同网格复用的划分记录。"""
    samples_dir = ctx.data / "samples" / "optimized_classification"
    gpkgs = [
        samples_dir / "1992" / "labels.gpkg",
        samples_dir / "2021" / "labels.gpkg",
    ]

    for p in gpkgs:
        if not p.is_file():
            raise FileNotFoundError(f"Labels GPKG not found: {p}")

    dfs: list[gpd.GeoDataFrame] = []
    for p in gpkgs:
        gdf = gpd.read_file(p, layer="labels")
        dfs.append(gdf)

    combined_gdf = gpd.GeoDataFrame(pd.concat(dfs, ignore_index=True), crs=dfs[0].crs)

    group_classes: dict[str, list[int]] = {}
    for _, row in combined_gdf.iterrows():
        gid = str(row["group_id"])
        cid = int(row["class_id"])
        group_classes.setdefault(gid, []).append(cid)

    group_primary: dict[str, int] = {}
    for gid, c_list in group_classes.items():
        # 每个空间组按出现次数最多的标注类别参与分层。
        counts = Counter(c_list)
        max_freq = max(counts.values())
        top_candidates = sorted([c for c, freq in counts.items() if freq == max_freq])
        group_primary[gid] = top_candidates[0]

    sampling_cfg = ctx.config.get("sampling", {})
    train_frac = float(sampling_cfg.get("train_fraction", 0.70))
    holdout_frac = float(sampling_cfg.get("holdout_fraction", 0.30))
    min_holdout = int(sampling_cfg.get("minimum_holdout_groups_per_class", 2))
    sample_version = str(sampling_cfg.get("sample_version", "v1"))
    split_id = str(sampling_cfg.get("split_id", "spatial_stratified_v1"))

    split_map: dict[str, str] = {}
    class_dist: dict[str, dict[str, int]] = {}

    for c in CLASS_ORDER:
        c_groups = sorted([g for g, prim in group_primary.items() if prim == c])
        n_groups = len(c_groups)

        if n_groups < min_holdout:
            raise ValueError(
                f"Class {c} has only {n_groups} spatial groups, which is fewer than "
                f"the required minimum of {min_holdout} holdout groups."
            )

        n_holdout = max(min_holdout, int(round(n_groups * holdout_frac)))
        n_train = n_groups - n_holdout
        if n_train < 1:
            raise ValueError(
                f"Class {c} has {n_groups} groups, not enough to allocate at least 1 train group "
                f"and {n_holdout} holdout groups."
            )

        train_g = c_groups[:n_train]
        holdout_g = c_groups[n_train:]

        for g in train_g:
            split_map[g] = "train"
        for g in holdout_g:
            split_map[g] = "holdout"

        class_dist[str(c)] = {
            "total_groups": n_groups,
            "train_groups": len(train_g),
            "holdout_groups": len(holdout_g),
        }

    out_dir = ctx.reports / "optimized_classification" / run_id / "samples"
    out_dir.mkdir(parents=True, exist_ok=True)
    split_path = out_dir / "split.json"

    payload = {
        "sample_version": sample_version,
        "split_id": split_id,
        "seed": seed,
        "total_groups": len(split_map),
        "train_groups_count": sum(1 for v in split_map.values() if v == "train"),
        "holdout_groups_count": sum(1 for v in split_map.values() if v == "holdout"),
        "class_distribution": class_dist,
        "groups": split_map,
    }

    with open(split_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)

    return split_path


def _extract_rois_pixels(
    labels_gdf: gpd.GeoDataFrame,
    valid_mask: np.ndarray,
    transform: rasterio.Affine,
    split_map: dict[str, str],
    year: int,
    res: int,
) -> tuple[dict[tuple[int, int], dict[str, Any]], dict[tuple[int, int], dict[str, Any]], np.ndarray]:
    """按像元中心与地块的关系提取有效标注，分别返回训练记录、留出记录和留出足迹。"""
    height, width = valid_mask.shape
    # 整块留出足迹单独保存，供后续超像素筛选排除跨界对象。
    holdout_raster = np.zeros((height, width), dtype=np.uint8)

    manual_train_dict: dict[tuple[int, int], dict[str, Any]] = {}
    manual_holdout_dict: dict[tuple[int, int], dict[str, Any]] = {}

    for _, row in labels_gdf.iterrows():
        geom = row.geometry
        if geom.is_empty:
            continue

        roi_id = str(row["roi_id"])
        group_id = str(row["group_id"])
        class_id = int(row["class_id"])
        split_assignment = split_map.get(group_id, "train")

        bounds = geom.bounds
        win = rasterio.windows.from_bounds(*bounds, transform=transform).round_offsets().round_lengths()
        r_start = max(0, int(win.row_off))
        c_start = max(0, int(win.col_off))
        r_stop = min(height, int(win.row_off + win.height) + 1)
        c_stop = min(width, int(win.col_off + win.width) + 1)

        if r_stop <= r_start or c_stop <= c_start:
            continue

        sub_win = rasterio.windows.Window(c_start, r_start, c_stop - c_start, r_stop - r_start)
        sub_transform = rasterio.windows.transform(sub_win, transform)

        geom_mask = rasterio.features.geometry_mask(
            [geom],
            out_shape=(int(sub_win.height), int(sub_win.width)),
            transform=sub_transform,
            invert=True,
            all_touched=False,
        )

        local_rows, local_cols = np.where(geom_mask)
        for lr, lc in zip(local_rows, local_cols):
            r = r_start + lr
            c = c_start + lc
            if not (0 <= r < height and 0 <= c < width):
                continue

            coord = (r, c)
            sample_item = {
                "sample_id": f"s_{year}_{res}m_{r:04d}_{c:04d}",
                "group_id": group_id,
                "row": r,
                "col": c,
                "class_id": class_id,
                "origin": "manual",
                "source_roi_id": roi_id,
            }

            if split_assignment == "holdout":
                holdout_raster[r, c] = 1
                if valid_mask[r, c] == 1:
                    manual_holdout_dict[coord] = sample_item
            else:
                if valid_mask[r, c] == 1:
                    manual_train_dict[coord] = sample_item

    return manual_train_dict, manual_holdout_dict, holdout_raster


def build_pixel_samples(
    ctx: ProjectContext,
    run_id: str,
    inputs: Inputs,
    split: Path,
) -> SampleFiles:
    """依据冻结分组写入像元表与掩膜，单独记录人工标签和可选变化向量迁移标签的数量。"""
    key = inputs.key
    year = key.year
    res = key.resolution_m

    if not Path(split).is_file():
        raise FileNotFoundError(f"Split file not found: {split}")

    with open(split, "r", encoding="utf-8") as f:
        split_data: dict[str, Any] = json.load(f)
    split_map: dict[str, str] = split_data.get("groups", {})

    out_samples_dir = ctx.outputs / "optimized_classification" / run_id / str(year) / f"{res}m" / "samples"
    report_grid_dir = ctx.reports / "optimized_classification" / run_id / str(year) / f"{res}m"
    holdout_report_dir = report_grid_dir / "holdout"

    out_samples_dir.mkdir(parents=True, exist_ok=True)
    holdout_report_dir.mkdir(parents=True, exist_ok=True)

    train_csv_path = out_samples_dir / "train_pixels.csv"
    holdout_mask_path = out_samples_dir / "holdout_mask.tif"
    holdout_csv_path = holdout_report_dir / "holdout_pixels.csv"
    sampling_json_path = report_grid_dir / "sampling.json"

    with rasterio.open(inputs.valid_mask) as src_v:
        valid_mask = src_v.read(1)
        transform = src_v.transform
        crs = src_v.crs
        height, width = src_v.shape

    labels_path = ctx.data / "samples" / "optimized_classification" / str(year) / "labels.gpkg"
    if not labels_path.is_file():
        raise FileNotFoundError(f"Labels file not found: {labels_path}")

    labels_gdf = gpd.read_file(labels_path, layer="labels")
    if labels_gdf.crs != crs:
        labels_gdf = labels_gdf.to_crs(crs)

    manual_train_dict, manual_holdout_dict, holdout_raster = _extract_rois_pixels(
        labels_gdf=labels_gdf,
        valid_mask=valid_mask,
        transform=transform,
        split_map=split_map,
        year=year,
        res=res,
    )

    with rasterio.open(
        holdout_mask_path,
        "w",
        driver="GTiff",
        height=height,
        width=width,
        count=1,
        dtype=np.uint8,
        crs=crs,
        transform=transform,
        nodata=0,
    ) as dst_hm:
        dst_hm.write(holdout_raster, 1)

    cva_stats: dict[str, Any] = {"enabled": False}
    cva_transferred_dict: dict[tuple[int, int], dict[str, Any]] = {}

    if year == 1992 and ctx.config.get("cva", {}).get("enabled", True):
        common_dir = ctx.data / "processed" / "optimized_classification" / "common"
        ref_dir = ctx.data / "processed" / "optimized_classification" / "reference"
        rrn_92_path = common_dir / "rrn_1992_30m.tif"
        rrn_21_path = common_dir / "rrn_2021_30m.tif"
        valid_rrn_path = common_dir / "valid_rrn_30m.tif"
        clcd_path = ref_dir / "clcd_1992_30m.tif"
        clcd_map_path = ref_dir / "clcd_1992_mapping.json"

        for p in (rrn_92_path, rrn_21_path, valid_rrn_path, clcd_path, clcd_map_path):
            if not p.is_file():
                raise FileNotFoundError(f"CVA prerequisite file not found: {p}")

        with rasterio.open(rrn_92_path) as s92, rasterio.open(rrn_21_path) as s21:
            arr_92 = s92.read()
            arr_21 = s21.read()
            rrn_tf = s92.transform

        with rasterio.open(valid_rrn_path) as sv:
            valid_rrn = sv.read(1)

        with rasterio.open(clcd_path) as sc:
            clcd_arr = sc.read(1)

        with open(clcd_map_path, "r", encoding="utf-8") as f:
            clcd_map_info: dict[str, Any] = json.load(f)
        class_map: dict[str, Any] = clcd_map_info.get("class_map", {})

        labels_2021_path = ctx.data / "samples" / "optimized_classification" / "2021" / "labels.gpkg"
        gdf_2021 = gpd.read_file(labels_2021_path, layer="labels")
        if gdf_2021.crs != crs:
            gdf_2021 = gdf_2021.to_crs(crs)

        cva_candidates: list[dict[str, Any]] = []
        for _, row in gdf_2021.iterrows():
            gid = str(row["group_id"])
            if split_map.get(gid) != "train":
                continue

            roi_id_21 = str(row["roi_id"])
            cid_21 = int(row["class_id"])
            geom = row.geometry
            if geom.is_empty:
                continue

            bounds = geom.bounds
            win = rasterio.windows.from_bounds(*bounds, transform=rrn_tf).round_offsets().round_lengths()
            r0 = max(0, int(win.row_off))
            c0 = max(0, int(win.col_off))
            r1 = min(height, int(win.row_off + win.height) + 1)
            c1 = min(width, int(win.col_off + win.width) + 1)
            if r1 <= r0 or c1 <= c0:
                continue

            sub_w = rasterio.windows.Window(c0, r0, c1 - c0, r1 - r0)
            sub_tf = rasterio.windows.transform(sub_w, rrn_tf)
            geom_m = rasterio.features.geometry_mask(
                [geom],
                out_shape=(int(sub_w.height), int(sub_w.width)),
                transform=sub_tf,
                invert=True,
                all_touched=False,
            )

            lrows, lcols = np.where(geom_m)
            for lr, lc in zip(lrows, lcols):
                r = r0 + lr
                c = c0 + lc
                if not (0 <= r < height and 0 <= c < width):
                    continue
                if valid_rrn[r, c] == 1 and valid_mask[r, c] == 1:
                    diff = arr_21[:, r, c] - arr_92[:, r, c]
                    delta = float(np.sqrt(np.sum(diff ** 2)))
                    cva_candidates.append({
                        "row": r,
                        "col": c,
                        "group_id": gid,
                        "class_id_2021": cid_21,
                        "source_roi_id_2021": roi_id_21,
                        "delta": delta,
                    })

        percentile_val = float(ctx.config.get("cva", {}).get("percentile", 30.0))
        if cva_candidates:
            all_deltas = [cand["delta"] for cand in cva_candidates]
            threshold = float(np.percentile(all_deltas, percentile_val, method="linear"))
        else:
            threshold = 0.0

        transferred_count = 0
        rejected_delta_count = 0
        rejected_clcd_count = 0
        conflicts_manual_kept = 0
        conflicts_holdout_excluded = 0

        for cand in cva_candidates:
            r = cand["row"]
            c = cand["col"]
            delta = cand["delta"]
            raw_clcd = int(clcd_arr[r, c])
            mapped_clcd = class_map.get(str(raw_clcd))
            if mapped_clcd is None:
                mapped_clcd = class_map.get(raw_clcd)

            is_delta_ok = (delta <= threshold)
            is_clcd_ok = (mapped_clcd is not None and mapped_clcd == cand["class_id_2021"])

            if is_delta_ok and is_clcd_ok:
                coord = (r, c)
                # 迁移候选不得覆盖人工留出位置，否则同一地点会同时参与训练和评价。
                if coord in manual_holdout_dict:
                    conflicts_holdout_excluded += 1
                elif coord in manual_train_dict:
                    conflicts_manual_kept += 1
                else:
                    transferred_count += 1
                    cva_transferred_dict[coord] = {
                        "sample_id": f"s_{year}_{res}m_{r:04d}_{c:04d}",
                        "group_id": cand["group_id"],
                        "row": r,
                        "col": c,
                        "class_id": cand["class_id_2021"],
                        "origin": "cva_transfer",
                        "source_roi_id": cand["source_roi_id_2021"],
                    }
            else:
                if not is_delta_ok:
                    rejected_delta_count += 1
                if not is_clcd_ok:
                    rejected_clcd_count += 1

        cva_stats = {
            "enabled": True,
            "candidate_count": len(cva_candidates),
            "percentile": percentile_val,
            "threshold": threshold,
            "transferred_count": transferred_count,
            "rejected_delta_count": rejected_delta_count,
            "rejected_clcd_count": rejected_clcd_count,
            "conflicts_manual_kept": conflicts_manual_kept,
            "conflicts_holdout_excluded": conflicts_holdout_excluded,
        }

    train_pixels_list: list[dict[str, Any]] = list(manual_train_dict.values()) + list(cva_transferred_dict.values())
    train_pixels_list.sort(key=lambda x: (x["row"], x["col"]))

    holdout_pixels_list: list[dict[str, Any]] = list(manual_holdout_dict.values())
    holdout_pixels_list.sort(key=lambda x: (x["row"], x["col"]))

    csv_fields = ["sample_id", "group_id", "row", "col", "class_id", "origin", "source_roi_id"]

    with open(train_csv_path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=csv_fields)
        writer.writeheader()
        writer.writerows(train_pixels_list)

    with open(holdout_csv_path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=csv_fields)
        writer.writeheader()
        writer.writerows(holdout_pixels_list)

    class_summary: dict[str, dict[str, int]] = {}
    for c in CLASS_ORDER:
        tr_c = [x for x in train_pixels_list if x["class_id"] == c]
        ho_c = [x for x in holdout_pixels_list if x["class_id"] == c]
        class_summary[str(c)] = {
            "train_pixels": len(tr_c),
            "holdout_pixels": len(ho_c),
            "train_groups": len(set(x["group_id"] for x in tr_c)),
            "holdout_groups": len(set(x["group_id"] for x in ho_c)),
        }

    sampling_report = {
        "grid_key": [year, res],
        "run_id": run_id,
        "sample_version": split_data.get("sample_version", "v1"),
        "split_id": split_data.get("split_id", "spatial_stratified_v1"),
        "total_train_pixels": len(train_pixels_list),
        "total_holdout_pixels": len(holdout_pixels_list),
        "manual_train_pixels": len(manual_train_dict),
        "cva_transferred_pixels": len(cva_transferred_dict),
        "cva": cva_stats,
        "class_summary": class_summary,
    }

    with open(sampling_json_path, "w", encoding="utf-8") as f:
        json.dump(sampling_report, f, indent=2, ensure_ascii=False)

    return SampleFiles(
        train_csv=train_csv_path,
        holdout_mask=holdout_mask_path,
    )
