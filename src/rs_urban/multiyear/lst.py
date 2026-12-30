"""多期地表温度（LST）与城市热岛（SUHI）分析。

数据来源：Landsat Collection 2 Level-2 热红外产品。官方 ``ST_B10``/``ST_B6``
表面温度在本项目两期影像里被大面积填充（新都范围有效像元只有约 10%），因此
本模块按 USGS 单通道反演口径，用配套的 ``ST_TRAD``（大气层顶辐亮度）、
``ST_ATRAN``（大气透过率）、``ST_URAD``（上行辐射）、``ST_DRAD``（下行辐射）
与 ``ST_EMIS``（地表发射率）重算地表温度：

    L_surf = (L_toa - L_up) / τ - (1 - ε) * L_down
    T      = K2 / ln(K1 / L_surf + 1)          （K1/K2 取 MTL 常数）

重算结果先与官方 ``ST_B10`` 在有效像元上做交叉核验（记录偏差与平均绝对误差），
再用于热岛统计。

口径约定：
- 温度统一换算为摄氏度后写入 ``outputs/rasters/lst_{year}_30m.tif``，
  缺测为 -9999，投影与范围采用项目 30 m 网格；
- 城市热岛强度（SUHI）= 建设用地像元平均地表温度 − 乡村参考面
  （耕地与林草，剔除水体）平均地表温度，单位 ℃；
- 云与云阴影由 ``QA_PIXEL`` 的 bit3/bit4 排除；
- 街镇统计只使用该街镇范围内同时存在建设用地与乡村参考面的像元。

本模块不重新训练模型、不改变分类成果；报告里同时记录发射率来源、
交叉核验偏差、参考面构成与样本量，避免把热岛强度当成单一因素的因果结论。
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

import numpy as np
import rasterio
from rasterio.features import rasterize
from rasterio.warp import Resampling, reproject

from rs_urban.preprocess import parse_mtl_metadata

ST_BAND_NAMES = {"LANDSAT_5": "ST_B6", "TM": "ST_B6", "LANDSAT_8": "ST_B10",
                 "LANDSAT_9": "ST_B10", "OLI": "ST_B10"}
ST_QA_MAX_K = 5.0
NODATA_C = -9999.0
FILL = -9999


def _selected_scene(ctx, year: int) -> dict[str, str]:
    """按 ``data/catalog/scenes.csv`` 检索指定年份的 L2 产品记录。"""
    with open(ctx.data / "catalog" / "scenes.csv", "r", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            if int(row.get("year", 0)) == year and row.get("processing_level", "").upper() in ("L2SP", "L2SR"):
                if row.get("selection_status", "").lower() == "selected":
                    return row
    raise FileNotFoundError(f"scenes.csv 中没有年份 {year} 的 selected L2 产品")


def _grid(ctx) -> tuple[str, Any, int, int]:
    with open(ctx.data / "processed" / "grids" / "grid_30m.json", "r", encoding="utf-8") as handle:
        grid = json.load(handle)
    return grid["crs"], grid["transform"], int(grid["width"]), int(grid["height"])


def _read_aoi(ctx, width: int, height: int) -> np.ndarray:
    with rasterio.open(ctx.data / "processed" / "grids" / "aoi_30m.tif") as src:
        aoi = src.read(1)
    if aoi.shape != (height, width):
        raise ValueError("AOI 掩膜与 30 m 网格尺寸不一致")
    return aoi


def _find_st_band(scene_dir: Path, sensor: str) -> tuple[Path, str]:
    band = ST_BAND_NAMES.get(sensor.upper())
    if band is None:
        raise ValueError(f"不支持的传感器：{sensor}")
    matches = sorted(scene_dir.glob(f"*_{band}.TIF"))
    if not matches:
        raise FileNotFoundError(f"{scene_dir} 缺少 {band} 表面温度波段")
    return matches[0], band


def _st_scale_offset(mtl_path: Path, band: str) -> tuple[float, float]:
    meta = parse_mtl_metadata(mtl_path)
    mult = float(meta.get(f"SURFACE_TEMPERATURE_MULT_BAND_{band}", 0.00341802))
    add = float(meta.get(f"SURFACE_TEMPERATURE_ADD_BAND_{band}", 149.0))
    return mult, add


def _thermal_constants(mtl_path: Path, band: str) -> tuple[float, float]:
    meta = parse_mtl_metadata(mtl_path)
    number = band.replace("ST_B", "")
    k1 = float(meta.get(f"K1_CONSTANT_BAND_{number}", "nan"))
    k2 = float(meta.get(f"K2_CONSTANT_BAND_{number}", "nan"))
    if not np.isfinite(k1) or not np.isfinite(k2):
        raise ValueError(f"MTL 缺少 K1/K2 热辐射常数（BAND_{number}）")
    return k1, k2


def _read_float_band(scene_dir: Path, name: str, scale: float, fill_ok: bool = False) -> tuple[np.ndarray, Any, str]:
    """读取辅助波段并换算为物理量，填充值转为 NaN。"""
    path = next(iter(sorted(scene_dir.glob(f"*_{name}.TIF"))), None)
    if path is None:
        raise FileNotFoundError(f"{scene_dir} 缺少 {name} 波段")
    with rasterio.open(path) as src:
        data = src.read(1).astype(np.float32)
        transform, crs = src.transform, src.crs
    if not fill_ok:
        data = np.where(data == FILL, np.nan, data)
    return data * np.float32(scale), transform, crs.to_string()


def _reproject(values: np.ndarray, transform_src, crs_src: str, transform_dst, crs_dst: str,
               width: int, height: int, resampling: Resampling) -> np.ndarray:
    destination = np.full((height, width), np.nan, dtype=np.float32)
    reproject(
        source=values,
        destination=destination,
        src_transform=transform_src,
        src_crs=crs_src,
        dst_transform=transform_dst,
        dst_crs=crs_dst,
        resampling=resampling,
        src_nodata=np.nan,
        dst_nodata=np.nan,
    )
    return destination


def _single_channel_lst(scene_dir: Path, mtl_path: Path, band: str) -> tuple[np.ndarray, Any, str, dict[str, Any]]:
    """按 USGS 单通道口径从大气产品重算地表温度（K）。"""
    # 读取传感器热红外普朗克定标常数 K1、K2（L5 TM 对应 B6，L8 TIRS 对应 B10）
    k1, k2 = _thermal_constants(mtl_path, band)
    # 依次读取官方 L2SP 配套的 5 个大气与发射率辅助波段，并按 USGS 官方比例因子换算物理量
    toa, transform, crs = _read_float_band(scene_dir, "ST_TRAD", 0.001)       # 大气层顶热红外辐亮度
    a_tran, _, _ = _read_float_band(scene_dir, "ST_ATRAN", 0.0001)            # 大气透过率 τ
    up_rad, _, _ = _read_float_band(scene_dir, "ST_URAD", 0.001)              # 大气上行辐射
    down_rad, _, _ = _read_float_band(scene_dir, "ST_DRAD", 0.001)            # 大气下行辐射
    emissivity, _, _ = _read_float_band(scene_dir, "ST_EMIS", 0.0001)         # 地表发射率 ε

    # 发射率缺测像元按经验值 0.97 填补，避免整片失效
    emissivity = np.where(np.isfinite(emissivity) & (emissivity > 0.5), emissivity, np.float32(0.97))
    with np.errstate(invalid="ignore", divide="ignore"):
        # 核心反演公式 1：扣除大气上下行辐射和透过率衰减，还原真实地表热辐射亮度 L_surf
        surface_radiance = (toa - up_rad) / a_tran - (1.0 - emissivity) * down_rad
        # 核心反演公式 2：用普朗克定律逆公式把地表辐亮度转为开尔文温度（K）
        kelvin = k2 / np.log(k1 / surface_radiance + 1.0)
    # 剔除物理上不可能的极端异常温度（<200 K 或 >400 K）
    kelvin = np.where(np.isfinite(kelvin) & (kelvin > 200.0) & (kelvin < 400.0), kelvin, np.nan).astype(np.float32)
    stats = {
        "band": band,
        "k1": k1,
        "k2": k2,
        "emissivity_band": "ST_EMIS（缺测按 0.97 处理）",
    }
    return kelvin, transform, crs, stats


def _cloud_mask(scene_dir: Path, transform_dst, crs_dst: str, width: int, height: int) -> np.ndarray | None:
    """利用 QA_PIXEL 质量波段提取云（bit3）、云影（bit4）与填充（bit0）掩膜，避免云顶低温拉低地表均温。"""
    path = next(iter(sorted(scene_dir.glob("*_QA_PIXEL.TIF"))), None)
    if path is None:
        return None
    with rasterio.open(path) as src:
        qa = src.read(1).astype(np.uint16)
        transform, crs = src.transform, src.crs
    # 位运算提取坏像元：bit3=云，bit4=云阴影，bit0=无效填充
    bad = (((qa >> 3) & 1) | ((qa >> 4) & 1) | (qa & 1)).astype(np.float32)
    bad = _reproject(bad, transform, crs.to_string(), transform_dst, crs_dst, width, height, Resampling.nearest)
    return np.nan_to_num(bad, nan=1.0) > 0.5


def build_lst(ctx, year: int) -> dict[str, Any]:
    """生成指定年份的地表温度栅格与热岛统计。

    Args:
        ctx: 项目运行上下文。
        year: 目标年份（须在 scenes.csv 中登记为 selected L2 产品）。

    Returns:
        含温度统计与街镇表地址的摘要字典，同时写出
        ``outputs/rasters/lst_{year}_30m.tif`` 与
        ``reports/bcd/lst_{year}.json``。
    """
    scene = _selected_scene(ctx, year)
    sensor = scene["sensor"].upper()
    scene_dir = (ctx.data / scene["scene_dir"].replace("data/", "", 1)
                 if scene["scene_dir"].startswith("data/") else ctx.data / scene["scene_dir"])
    mtl_path = (ctx.data / scene["mtl_path"].replace("data/", "", 1)
                if scene["mtl_path"].startswith("data/") else ctx.data / scene["mtl_path"])

    grid_crs, grid_transform, width, height = _grid(ctx)
    transform_dst = rasterio.Affine.from_gdal(*grid_transform)
    aoi = _read_aoi(ctx, width, height)

    st_path, band = _find_st_band(scene_dir, sensor)
    mult, add = _st_scale_offset(mtl_path, band)

    # 1) 单通道反演（全幅有效），作为主口径。
    kelvin, native_transform, native_crs, method_stats = _single_channel_lst(scene_dir, mtl_path, band)
    lst_k = _reproject(kelvin, native_transform, native_crs, transform_dst, grid_crs, width, height, Resampling.bilinear)

    # 2) 官方 ST 产品用于交叉核验（本景被大面积填充）。
    with rasterio.open(st_path) as src:
        st_dn = src.read(1)
        st_kelvin = np.where(st_dn > 0, st_dn.astype(np.float32) * mult + add, np.nan).astype(np.float32)
        official = _reproject(st_kelvin, src.transform, src.crs.to_string(), transform_dst, grid_crs,
                              width, height, Resampling.bilinear)
    official_valid = np.isfinite(official) & (aoi == 1)
    overlap = official_valid & np.isfinite(lst_k)
    crosscheck: dict[str, Any] = {
        "official_coverage_in_aoi": round(float(np.count_nonzero(official_valid) / max(np.count_nonzero(aoi == 1), 1)), 4),
    }
    if np.count_nonzero(overlap) > 1000:
        diff = lst_k[overlap] - official[overlap]
        crosscheck.update({
            "overlap_pixels": int(np.count_nonzero(overlap)),
            "bias_k": round(float(np.mean(diff)), 3),
            "mae_k": round(float(np.mean(np.abs(diff))), 3),
        })

    # 3) 云与云阴影排除。
    cloud = _cloud_mask(scene_dir, transform_dst, grid_crs, width, height)
    lulc_path = ctx.outputs / "rasters" / f"lulc_{year}_final_30m.tif"
    if not lulc_path.exists():
        raise FileNotFoundError(f"缺少 {year} 年分类成果：{lulc_path}")
    with rasterio.open(lulc_path) as src:
        lulc = src.read(1)

    # 4) 换算为摄氏度，并按分类图拆分城市面（类 1）与乡村参考面（耕地类 2 + 林草类 3，剔除水体类 4）
    valid = (aoi == 1) & np.isfinite(lst_k) & (lulc > 0)
    if cloud is not None:
        valid &= ~cloud
    lst_c = np.where(valid, lst_k - np.float32(273.15), np.nan)

    urban_mask = valid & (lulc == 1)
    rural_mask = valid & np.isin(lulc, [2, 3])
    water_mask = valid & (lulc == 4)

    # 核心热岛指标：SUHI = 建设用地地表均温 − 乡村参考面地表均温（℃）
    urban_values = lst_c[urban_mask]
    rural_values = lst_c[rural_mask]
    urban_mean = float(np.mean(urban_values)) if urban_values.size else float("nan")
    rural_mean = float(np.mean(rural_values)) if rural_values.size else float("nan")
    rural_std = float(np.std(rural_values)) if rural_values.size else float("nan")
    suhi = urban_mean - rural_mean if np.isfinite(urban_mean) and np.isfinite(rural_mean) else float("nan")

    # 街镇级统计
    township_rows: list[dict[str, Any]] = []
    townships_path = ctx.data / "processed" / "boundaries" / "source" / "xindu_2021_townships.gpkg"
    if townships_path.exists():
        import geopandas as gpd

        vectors = gpd.read_file(townships_path).to_crs(grid_crs)
        for _, row in vectors.iterrows():
            geometry = row.geometry
            if geometry is None or geometry.is_empty:
                continue
            unit = rasterize(
                [(geometry, 1)], out_shape=(height, width), transform=transform_dst,
                fill=0, dtype="uint8", all_touched=False,
            )
            u = urban_mask & (unit == 1)
            r = rural_mask & (unit == 1)
            if not np.any(u) or not np.any(r):
                township_rows.append({
                    "unit_id": str(row.get("unit_id", "")), "name": str(row.get("name", "")),
                    "urban_area_km2": round(float(np.count_nonzero(u)) * 900.0 / 1e6, 4),
                    "urban_mean_c": None, "rural_mean_c": None, "suhi_c": None,
                })
                continue
            u_mean = float(np.mean(lst_c[u]))
            r_mean = float(np.mean(lst_c[r]))
            township_rows.append({
                "unit_id": str(row.get("unit_id", "")), "name": str(row.get("name", "")),
                "urban_area_km2": round(float(np.count_nonzero(u)) * 900.0 / 1e6, 4),
                "urban_mean_c": round(u_mean, 3), "rural_mean_c": round(r_mean, 3),
                "suhi_c": round(u_mean - r_mean, 3),
            })

    valid_values = lst_c[valid] if np.any(valid) else np.array([], dtype=np.float32)
    hot_fraction = float("nan")
    if np.isfinite(rural_mean) and np.isfinite(rural_std) and rural_std > 0 and urban_values.size:
        hot_threshold = rural_mean + 1.5 * rural_std
        hot_fraction = float(np.count_nonzero(urban_values >= hot_threshold) / urban_values.size)

    out_raster = ctx.outputs / "rasters" / f"lst_{year}_30m.tif"
    out_raster.parent.mkdir(parents=True, exist_ok=True)
    profile = {
        "driver": "GTiff", "dtype": "float32", "count": 1,
        "crs": grid_crs, "transform": transform_dst,
        "width": width, "height": height, "nodata": NODATA_C, "compress": "lzw",
    }
    with rasterio.open(out_raster, "w", **profile) as dst:
        dst.write(np.where(valid, np.nan_to_num(lst_c, nan=NODATA_C), NODATA_C).astype(np.float32), 1)

    summary: dict[str, Any] = {
        "year": int(year),
        "scene": scene["product_id"],
        "sensor": sensor,
        "band": band,
        "lst_unit": "degC",
        "lst_method": "单通道反演（ST_TRAD/ATRAN/URAD/DRAD/EMIS，K1/K2 取 MTL）",
        "lst_raster": str(out_raster.relative_to(ctx.root)),
        "coverage_in_aoi": round(float(np.count_nonzero(valid) / max(np.count_nonzero(aoi == 1), 1)), 4),
        "cloud_shadow_excluded": bool(cloud is not None),
        "crosscheck": crosscheck,
        "thermal_constants": method_stats,
        "valid_pixels": int(np.count_nonzero(valid)),
        "urban_pixels": int(urban_values.size),
        "rural_pixels": int(rural_values.size),
        "water_pixels_excluded": int(np.count_nonzero(water_mask)),
        "urban_mean_c": round(urban_mean, 3) if np.isfinite(urban_mean) else None,
        "rural_mean_c": round(rural_mean, 3) if np.isfinite(rural_mean) else None,
        "suhi_c": round(suhi, 3) if np.isfinite(suhi) else None,
        "urban_hot_fraction_1p5sd": round(hot_fraction, 4) if np.isfinite(hot_fraction) else None,
        "lst_p05_c": round(float(np.percentile(valid_values, 5)), 3) if valid_values.size else None,
        "lst_p50_c": round(float(np.percentile(valid_values, 50)), 3) if valid_values.size else None,
        "lst_p95_c": round(float(np.percentile(valid_values, 95)), 3) if valid_values.size else None,
        "urban_reference": "分类栅格类别 1（城镇及建设用地）",
        "rural_reference": "分类栅格类别 2、3（耕地、林草植被），不含水体",
        "townships": township_rows,
    }
    report = ctx.reports / "bcd" / f"lst_{year}.json"
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    summary["report"] = str(report.relative_to(ctx.root))
    return summary