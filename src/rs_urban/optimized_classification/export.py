"""将已选分类结果整理为矢量、地图叠加层和方法对照图。"""

from __future__ import annotations

import json
import os
import shutil
import sys
import zipfile
from pathlib import Path
from typing import Any

if "GDAL_DATA" not in os.environ:
    _conda_gdal = Path(sys.executable).parent / "Library" / "share" / "gdal"
    if _conda_gdal.exists():
        os.environ["GDAL_DATA"] = str(_conda_gdal)
if "PROJ_DATA" not in os.environ:
    _conda_proj = Path(sys.executable).parent / "Library" / "share" / "proj"
    if _conda_proj.exists():
        os.environ["PROJ_DATA"] = str(_conda_proj)

import geopandas as gpd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans", "sans-serif"]
plt.rcParams["axes.unicode_minus"] = False
from matplotlib.colors import BoundaryNorm, ListedColormap
import numpy as np
from PIL import Image
import rasterio
from rasterio.features import shapes
from rasterio.warp import Resampling, calculate_default_transform, reproject, transform_bounds
from shapely.geometry import shape

from rs_urban.contracts import ProjectContext
from rs_urban.optimized_classification.contracts import (
    CLASS_NAMES,
    CLASS_ORDER,
    GridKey,
)

COLOR_MAP_RGBA: dict[int, tuple[int, int, int, int]] = {
    1: (230, 0, 0, 255),
    2: (255, 255, 0, 255),
    3: (0, 166, 0, 255),
    4: (0, 77, 168, 255),
}


def load_study_area_geometry(ctx: ProjectContext) -> Any:
    """读取并合并研究区边界几何，供导出时裁剪地物。"""
    candidates = [
        ctx.data / "processed" / "optimized_classification" / "boundaries" / "xindu_2021.gpkg",
        ctx.data / "processed" / "boundaries" / "xindu_2021.gpkg",
        ctx.data / "boundaries" / "xindu_2021.gpkg",
    ]
    for p in candidates:
        if p.is_file():
            try:
                gdf = gpd.read_file(p, layer="study_area")
                if not gdf.empty:
                    geom = gdf.geometry
                    return geom.union_all() if hasattr(geom, "union_all") else geom.unary_union
            except Exception:
                continue
    return None


def _find_final_raster(ctx: ProjectContext, run_id: str, key: GridKey) -> Path:
    """按批次和网格查找空间优化后的分类栅格。"""
    year, res = key.year, key.resolution_m
    filename = f"lulc_{year}_{res}m.tif"
    candidates = [
        ctx.outputs / "optimized_classification" / run_id / f"{year}/{res}m" / "final" / filename,
        ctx.outputs / run_id / f"{year}/{res}m" / "final" / filename,
        ctx.outputs / f"{year}/{res}m" / "final" / filename,
        ctx.outputs / "optimized_classification" / run_id / filename,
        ctx.outputs / filename,
    ]
    for c in candidates:
        if c.is_file():
            return c
    raise FileNotFoundError(
        f"Final classification raster for {key} not found. Checked candidates: {candidates}"
    )


def _find_baseline_raster(ctx: ProjectContext, run_id: str, model_id: str) -> Path | None:
    """定位指定的像元对照图，缺少该成果时返回 None。"""
    filename = f"{model_id}.tif"
    candidates = [
        ctx.outputs / "optimized_classification" / run_id / "2021/30m/baselines" / filename,
        ctx.outputs / run_id / "2021/30m/baselines" / filename,
        ctx.outputs / "2021/30m/baselines" / filename,
        ctx.outputs / "baselines" / filename,
    ]
    for c in candidates:
        if c.is_file():
            return c
    return None


def _find_evaluation_json(ctx: ProjectContext, run_id: str, key: GridKey) -> Path | None:
    """查找该网格的精度记录，供成果索引引用。"""
    year, res = key.year, key.resolution_m
    candidates = [
        ctx.reports / "optimized_classification" / run_id / f"{year}/{res}m" / "evaluation" / "evaluation.json",
        ctx.reports / run_id / f"{year}/{res}m" / "evaluation" / "evaluation.json",
        ctx.reports / f"{year}/{res}m" / "evaluation" / "evaluation.json",
    ]
    for c in candidates:
        if c.is_file():
            return c
    return None


def export_shapefile_archive(
    tif_path: Path,
    study_area_geom: Any,
    year: int,
    out_zip: Path,
    scratch_dir: Path,
) -> Path:
    """将同类区域转成矢量面并打包配套文件，返回压缩包位置。"""
    out_zip.parent.mkdir(parents=True, exist_ok=True)
    stem = tif_path.stem

    with rasterio.open(tif_path) as src:
        arr = src.read(1)
        transform = src.transform
        crs = src.crs

    valid_mask = (arr >= 1) & (arr <= 4)
    records: list[dict[str, Any]] = []

    for geom_dict, val in shapes(arr, mask=valid_mask, transform=transform):
        poly = shape(geom_dict)
        if study_area_geom is not None:
            poly = poly.intersection(study_area_geom)
            if poly.is_empty:
                continue

        cid = int(val)
        cname = CLASS_NAMES.get(cid, f"Class_{cid}")
        area_km2 = float(poly.area / 1e6)

        records.append({
            "class_id": cid,
            "class_name": cname,
            "year": int(year),
            "area_km2": round(area_km2, 6),
            "geometry": poly,
        })

    tmp_dir = scratch_dir / f"tmp_shp_{stem}"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    tmp_shp_path = tmp_dir / f"{stem}.shp"

    if records:
        gdf = gpd.GeoDataFrame(records, crs=crs)
    else:
        gdf = gpd.GeoDataFrame(
            columns=["class_id", "class_name", "year", "area_km2", "geometry"],
            crs=crs,
        )

    gdf.to_file(tmp_shp_path, driver="ESRI Shapefile", encoding="utf-8")
    cpg_path = tmp_shp_path.with_suffix(".cpg")
    cpg_path.write_text("UTF-8\n", encoding="utf-8")

    with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED) as zf:
        for ext in (".shp", ".shx", ".dbf", ".prj", ".cpg"):
            member_path = tmp_dir / f"{stem}{ext}"
            if member_path.is_file():
                zf.write(member_path, arcname=member_path.name)

    shutil.rmtree(tmp_dir, ignore_errors=True)
    return out_zip


def export_map_overlay_png(
    tif_path: Path,
    out_png: Path,
) -> tuple[Path, list[float], list[float]]:
    """生成地图叠加图，返回图片路径、经纬度范围与投影范围。"""
    out_png.parent.mkdir(parents=True, exist_ok=True)

    with rasterio.open(tif_path) as src:
        dst_crs = "EPSG:3857"
        transform_3857, width_3857, height_3857 = calculate_default_transform(
            src.crs, dst_crs, src.width, src.height, *src.bounds
        )

        dest_arr = np.zeros((height_3857, width_3857), dtype=np.uint8)
        reproject(
            source=rasterio.band(src, 1),
            destination=dest_arr,
            src_transform=src.transform,
            src_crs=src.crs,
            dst_transform=transform_3857,
            dst_crs=dst_crs,
            resampling=Resampling.nearest,
            src_nodata=0,
            dst_nodata=0,
        )

        w84_bounds = transform_bounds(src.crs, "EPSG:4326", *src.bounds)
        bounds_lonlat = [round(float(b), 6) for b in w84_bounds]

    min_x = transform_3857[2]
    max_y = transform_3857[5]
    max_x = min_x + width_3857 * transform_3857[0]
    min_y = max_y + height_3857 * transform_3857[4]
    image_bounds_3857 = [round(float(min_x), 2), round(float(min_y), 2), round(float(max_x), 2), round(float(max_y), 2)]

    rgba = np.zeros((height_3857, width_3857, 4), dtype=np.uint8)
    for cid, color in COLOR_MAP_RGBA.items():
        rgba[dest_arr == cid] = color

    img = Image.fromarray(rgba, mode="RGBA")
    img.save(out_png)
    return out_png, bounds_lonlat, image_bounds_3857


def generate_ablation_figure(
    svm_path: Path,
    rf_path: Path,
    obia_path: Path,
    out_fig: Path,
) -> Path:
    """把两种像元基线和对象分类按统一配色排在同一图上。"""
    out_fig.parent.mkdir(parents=True, exist_ok=True)

    with rasterio.open(svm_path) as s1:
        arr_svm = s1.read(1)
    with rasterio.open(rf_path) as s2:
        arr_rf = s2.read(1)
    with rasterio.open(obia_path) as s3:
        arr_obia = s3.read(1)

    h, w = arr_obia.shape

    win_h = max(8, int(h * 0.35))
    win_w = max(8, int(w * 0.35))

    r1 = min(h - win_h, int(h * 0.55))
    c1 = min(w - win_w, int(w * 0.10))
    s1_slice = (slice(r1, r1 + win_h), slice(c1, c1 + win_w))

    r2 = min(h - win_h, int(h * 0.15))
    c2 = min(w - win_w, int(w * 0.50))
    s2_slice = (slice(r2, r2 + win_h), slice(c2, c2 + win_w))

    cmap = ListedColormap(["#FFFFFF", "#E60000", "#FFFF00", "#00A600", "#004DA8"])
    norm = BoundaryNorm([-0.5, 0.5, 1.5, 2.5, 3.5, 4.5], 5)

    fig, axes = plt.subplots(2, 3, figsize=(12, 8), dpi=150)
    windows = [("大丰毗河沿岸", s1_slice), ("新繁林盘", s2_slice)]
    models = [("SVM (6-band)", arr_svm), ("RF (13-indices)", arr_rf), ("OBIA-Stacking", arr_obia)]

    for row_idx, (win_name, w_slice) in enumerate(windows):
        for col_idx, (model_name, arr_m) in enumerate(models):
            ax = axes[row_idx, col_idx]
            sub_arr = arr_m[w_slice]
            ax.imshow(sub_arr, cmap=cmap, norm=norm, interpolation="nearest")
            ax.set_title(f"{win_name} · {model_name}", fontsize=11)
            ax.set_xticks([])
            ax.set_yticks([])

    plt.suptitle("2021 年 30m 土地利用分类消融实验空间对比 (Ablation Comparison)", fontsize=14, y=0.98)
    plt.tight_layout()
    plt.savefig(out_fig, bbox_inches="tight")
    plt.close(fig)
    return out_fig


def export_classification(
    ctx: ProjectContext,
    run_id: str,
    approved_keys: list[GridKey],
    out_dir: Path | None = None,
) -> Path:
    """按传入的网格清单发布分类文件和图件，返回可用于查找成果的索引。"""
    if out_dir is not None:
        publish_dir = Path(out_dir)
        if publish_dir.name != run_id:
            publish_dir = publish_dir / "runs" / run_id
    else:
        publish_dir = ctx.outputs / "optimized_classification" / run_id / "publish" / "runs" / run_id

    files_dir = publish_dir / "files"
    scratch_dir = ctx.scratch / f"export_{run_id}"
    publish_dir.mkdir(parents=True, exist_ok=True)
    files_dir.mkdir(parents=True, exist_ok=True)
    scratch_dir.mkdir(parents=True, exist_ok=True)

    study_area_geom = load_study_area_geometry(ctx)

    layer_bounds_lonlat: dict[GridKey, list[float]] = {}
    layer_image_bounds_3857: dict[GridKey, list[float]] = {}
    file_artifacts: list[dict[str, Any]] = []

    for key in approved_keys:
        year = key.year
        res = key.resolution_m
        final_tif_src = _find_final_raster(ctx, run_id, key)

        dst_tif = files_dir / f"lulc_{year}_{res}m.tif"
        shutil.copy2(final_tif_src, dst_tif)

        tif_stat = dst_tif.stat()
        file_artifacts.append({
            "artifact_id": f"lulc_{year}_{res}m_raster",
            "title": f"{year} 年 {res}m 土地利用分类栅格",
            "kind": "raster",
            "filename": dst_tif.name,
            "path": f"runs/{run_id}/files/{dst_tif.name}",
            "media_type": "image/tiff",
            "size_bytes": tif_stat.st_size,
            "raster": {
                "grid_id": f"grid_{res}m",
                "crs": "EPSG:32648",
                "resolution_m": res,
                "band_count": 1,
                "nodata": 0,
                "value_unit": "class_code",
            },
        })

        dst_zip = files_dir / f"lulc_{year}_{res}m.zip"
        export_shapefile_archive(
            tif_path=dst_tif,
            study_area_geom=study_area_geom,
            year=year,
            out_zip=dst_zip,
            scratch_dir=scratch_dir,
        )
        zip_stat = dst_zip.stat()
        file_artifacts.append({
            "artifact_id": f"lulc_{year}_{res}m_zip",
            "title": f"{year} 年 {res}m 土地利用分类矢量数据包",
            "kind": "vector_archive",
            "filename": dst_zip.name,
            "path": f"runs/{run_id}/files/{dst_zip.name}",
            "media_type": "application/zip",
            "size_bytes": zip_stat.st_size,
            "raster": None,
        })

        dst_png = files_dir / f"lulc_{year}_{res}m.png"
        _, b_lonlat, b_3857 = export_map_overlay_png(
            tif_path=dst_tif,
            out_png=dst_png,
        )
        layer_bounds_lonlat[key] = b_lonlat
        layer_image_bounds_3857[key] = b_3857

        png_stat = dst_png.stat()
        file_artifacts.append({
            "artifact_id": f"lulc_{year}_{res}m_png",
            "title": f"{year} 年 {res}m 土地利用分类地图覆盖图",
            "kind": "map_overlay",
            "filename": dst_png.name,
            "path": f"runs/{run_id}/files/{dst_png.name}",
            "media_type": "image/png",
            "size_bytes": png_stat.st_size,
            "raster": None,
        })

    fig_ablation_path = files_dir / "fig02_ablation.png"
    has_ablation_figure = False

    if GridKey(2021, 30) in approved_keys:
        svm_tif = _find_baseline_raster(ctx, run_id, "svm_6band")
        rf_tif = _find_baseline_raster(ctx, run_id, "rf_indices")
        obia_tif = files_dir / "lulc_2021_30m.tif"
        if svm_tif is not None and rf_tif is not None and obia_tif.is_file():
            generate_ablation_figure(svm_tif, rf_tif, obia_tif, fig_ablation_path)
            has_ablation_figure = True
            fig_stat = fig_ablation_path.stat()
            file_artifacts.append({
                "artifact_id": "fig02_ablation_file",
                "title": "SVM、RF、OBIA-Stacking 局部消融对比图",
                "kind": "figure",
                "filename": fig_ablation_path.name,
                "path": f"runs/{run_id}/files/{fig_ablation_path.name}",
                "media_type": "image/png",
                "size_bytes": fig_stat.st_size,
                "raster": None,
            })

    all_evaluations: list[dict[str, Any]] = []
    for key in approved_keys:
        eval_json_p = _find_evaluation_json(ctx, run_id, key)
        if eval_json_p is not None and eval_json_p.is_file():
            with open(eval_json_p, "r", encoding="utf-8") as f:
                payload = json.load(f)
                all_evaluations.extend(payload.get("evaluations", []))

    accuracy_doc = {
        "run_id": run_id,
        "data": {
            "class_order": list(CLASS_ORDER),
            "minimum_oa_exclusive": 0.75,
            "target_oa_exclusive": 0.88,
            "evaluations": all_evaluations,
        },
    }
    accuracy_path = publish_dir / "accuracy.json"
    with open(accuracy_path, "w", encoding="utf-8") as f:
        json.dump(accuracy_doc, f, indent=2, ensure_ascii=False)

    standard_classification_layers = [
        ("lulc_1992_30m", "1992 年 30m 土地利用分类", GridKey(1992, 30)),
        ("lulc_2021_30m", "2021 年 30m 土地利用分类", GridKey(2021, 30)),
        ("lulc_2021_15m", "2021 年 15m 土地利用分类", GridKey(2021, 15)),
    ]

    layers_list: list[dict[str, Any]] = []
    for layer_id, title, key in standard_classification_layers:
        year, res = key.year, key.resolution_m
        if key in approved_keys:
            layer_entry = {
                "layer_id": layer_id,
                "title": title,
                "kind": "image",
                "year": year,
                "resolution_m": res,
                "legend_id": "class",
                "ref": {
                    "status": "ready",
                    "path": f"runs/{run_id}/files/lulc_{year}_{res}m.png",
                    "reason": None,
                },
                "bounds_lonlat": layer_bounds_lonlat.get(key),
                "image_bounds_3857": layer_image_bounds_3857.get(key),
            }
        else:
            layer_entry = {
                "layer_id": layer_id,
                "title": title,
                "kind": "image",
                "year": year,
                "resolution_m": res,
                "legend_id": "class",
                "ref": {
                    "status": "not_available",
                    "path": None,
                    "reason": "not_verified",
                },
                "bounds_lonlat": None,
                "image_bounds_3857": None,
            }
        layers_list.append(layer_entry)

    figures_list = [
        {
            "figure_id": "fig02_ablation",
            "title": "SVM、RF、OBIA-Stacking 局部对比",
            "status": "ready" if has_ablation_figure else "not_available",
            "reason": None if has_ablation_figure else "not_computed",
            "artifact_ids": ["fig02_ablation_file"] if has_ablation_figure else [],
        }
    ]

    stacking_cfg = ctx.config.get("stacking", {}) if isinstance(ctx.config, dict) else {}
    postprocess_cfg = ctx.config.get("postprocess", {}).get("densecrf", {}) if isinstance(ctx.config, dict) else {}
    eval_cfg = ctx.config.get("evaluation", {}) if isinstance(ctx.config, dict) else {}

    steps_list = [
        {
            "step_id": "classification",
            "method": "obia_stacking",
            "status": "complete" if approved_keys else "not_run",
            "parameters": stacking_cfg,
            "source_ids": ["LC08", "LT05"],
            "artifact_ids": [f"lulc_{k.year}_{k.resolution_m}m_raster" for k in approved_keys],
        },
        {
            "step_id": "postprocess",
            "method": "densecrf",
            "status": "complete" if approved_keys else "not_run",
            "parameters": postprocess_cfg,
            "source_ids": [],
            "artifact_ids": [f"lulc_{k.year}_{k.resolution_m}m_raster" for k in approved_keys],
        },
        {
            "step_id": "independent_validation",
            "method": "confusion_matrix_holdout",
            "status": "complete" if all_evaluations else "not_run",
            "parameters": eval_cfg,
            "source_ids": ["holdout_pixels"],
            "artifact_ids": [],
        },
    ]

    index_payload = {
        "run_id": run_id,
        "layers": layers_list,
        "files": file_artifacts,
        "figures": figures_list,
        "steps": steps_list,
    }
    index_path = publish_dir / "classification-index.json"
    with open(index_path, "w", encoding="utf-8") as f:
        json.dump(index_payload, f, indent=2, ensure_ascii=False)

    shutil.rmtree(scratch_dir, ignore_errors=True)
    return index_path
