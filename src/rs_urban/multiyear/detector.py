"""多期地理探测器：相邻时段分别计算因子解释力（q）与交互类型。

口径约定（与 ``docs/19-multiyear-extension.md`` §4.3 一致）：

- 响应变量 ``ueii``：500 m 格网内建设用地的净增面积占格网共同有效面积与
  时段年数的比例（%/a），与 C 阶段 ``make_grid`` 的口径一致，只把面积来源
  换成 30 m 分类栅格像元计数；
- 因子：DEM 派生高程/坡度/TWI（全时段同值）+ 时段起点的“距既有建设用地
  距离”“1 km 邻域建设用地占比”（随起点年份变化）；
- 分层：分位 5 层；置换检验 199 次、随机种子取 project.toml 的
  ``random_seed``；交互类型沿用 ``rs_urban.detector.interaction_type``；
- 结果写入 ``reports/bcd/detector_multiperiod.json``，q 与 p 值按时段列出，
  不做因果推断，只报告空间关联。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import rasterio
from rasterio.features import rasterize
from scipy import ndimage

from rs_urban.detector import detect
from rs_urban.spatial import zonal_factors

CELL_M2 = 900.0
TERRAIN_FACTORS = ("elevation", "slope", "twi")
BUILT_FACTORS = ("built_distance", "built_share_1km")


def _grid(ctx):
    with open(ctx.data / "processed" / "grids" / "grid_30m.json", "r", encoding="utf-8") as handle:
        grid = json.load(handle)
    return (grid["crs"], rasterio.Affine.from_gdal(*grid["transform"]),
            int(grid["width"]), int(grid["height"]))


def _district(ctx, crs, transform, width, height) -> np.ndarray:
    """行政区栅格（1=区内）。"""
    import geopandas as gpd

    frame = gpd.read_file(ctx.data / "processed" / "boundaries" / "xindu_2021.gpkg",
                          layer="study_area").to_crs(crs)
    return rasterize([(geom, 1) for geom in frame.geometry if geom is not None],
                     out_shape=(height, width), transform=transform,
                     fill=0, dtype="uint8").astype(bool)


def _read_lulc(ctx, year, width, height) -> np.ndarray:
    path = ctx.outputs / "rasters" / f"lulc_{year}_final_30m.tif"
    if not path.exists():
        raise FileNotFoundError(f"缺少 {year} 年最终分类：{path}")
    with rasterio.open(path) as src:
        data = src.read(1)
        if data.shape != (height, width):
            raise ValueError(f"{year} 年分类栅格与项目网格尺寸不一致")
    return data


def _valid_mask(ctx, crs, transform, width, height) -> np.ndarray:
    with rasterio.open(ctx.data / "processed" / "grids" / "aoi_30m.tif") as src:
        aoi = src.read(1) > 0
    if aoi.shape != (height, width):
        raise ValueError("AOI 掩膜与 30 m 网格尺寸不一致")
    return aoi


def _terrain_arrays(ctx, transform, crs, width, height, common) -> dict[str, np.ndarray]:
    from rs_urban.preprocess import _compute_terrain_arrays

    settings = ctx.config["feature_stack"]
    dem = ctx.data / settings["dem_path"]
    if not dem.exists():
        raise FileNotFoundError(f"缺少 DEM：{dem}")
    elevation, slope, twi, valid = _compute_terrain_arrays(
        dem, transform, crs, height, width,
        ctx.config["float_nodata"], settings["dem_smooth_window"], settings["twi_buffer_cells"],
    )
    nodata = ctx.config["float_nodata"]
    out = {}
    for name, data in (("elevation", elevation), ("slope", slope), ("twi", twi)):
        out[name] = np.where(valid & common & np.isfinite(data) & (data != nodata), data, np.nan)
    return out


def _built_arrays(built: np.ndarray, cell_m: float) -> dict[str, np.ndarray]:
    """计算时段起点建设用地的两个空间邻近因子：距既有建筑距离与 1 km 邻域建设占比。"""
    # 欧氏距离变换：计算每个非建设像元到最近已有建设用地的直线距离（单位：米）
    distance = ndimage.distance_transform_edt(~built, sampling=(cell_m, cell_m))
    # 33×33 像元均值滤波（33 × 30 m ≈ 990 m ≈ 1 km），衡量周边 1 公里范围内的已建密集程度
    share = ndimage.uniform_filter(built.astype("float32"), size=33)  # 约 990 m
    return {"built_distance": distance, "built_share_1km": share}


def _grid_table(study_geom, common_mask, added_mask, lost_mask, transform, width, height,
                size_m: float, years: int, coverage_min: float):
    """500 m 格网表：ueii 来自像元计数，格网几何用于因子分区统计。"""
    import geopandas as gpd
    from shapely.geometry import Point, box

    if size_m <= 0 or years <= 0:
        raise ValueError("格网边长与时段年数必须为正。")
    # 以 500 m 为步长生成覆盖新都区外包框的规则网格，并映射到 30 m 栅格行列索引
    bounds = study_geom.bounds
    start_x = np.floor(bounds[0] / size_m) * size_m
    start_y = np.floor(bounds[1] / size_m) * size_m
    xs = start_x + np.arange(int(np.ceil((bounds[2] - start_x) / size_m)) + 1) * size_m
    ys = start_y + np.arange(int(np.ceil((bounds[3] - start_y) / size_m)) + 1) * size_m
    rows = np.floor((ys - transform.f) / transform.e).astype(int)
    cols = np.floor((xs - transform.c) / transform.a).astype(int)
    records = []
    for r, (y0, y1) in enumerate(zip(ys[:-1], ys[1:])):
        top = int(min(rows[r], rows[r + 1]))
        bottom = int(max(rows[r], rows[r + 1]))
        for c, (x0, x1) in enumerate(zip(xs[:-1], xs[1:])):
            left = int(min(cols[c], cols[c + 1]))
            right = int(max(cols[c], cols[c + 1]))
            if right <= 0 or left >= width or bottom <= 0 or top >= height:
                continue
            left, right = max(left, 0), min(right, width)
            top, bottom = max(top, 0), min(bottom, height)
            if right <= left or bottom <= top:
                continue
            cell = (slice(top, bottom), slice(left, right))
            center_x, center_y = (x0 + x1) / 2.0, (y0 + y1) / 2.0
            # 只保留格网中心落在区界内、且共同有效像元占比 >= 80% 的完整格网（约 1,244 个）
            if not study_geom.contains(Point(center_x, center_y)):
                continue
            total = (bottom - top) * (right - left)
            common = int(np.count_nonzero(common_mask[cell]))
            if total == 0 or common / total < coverage_min:
                continue
            added = int(np.count_nonzero(added_mask[cell]))
            lost = int(np.count_nonzero(lost_mask[cell]))
            records.append({
                "grid_id": f"{r}_{c}",
                "geometry": box(x0, y0, x0 + size_m, y0 + size_m),
                "area_m2": float(total * CELL_M2),
                "common_m2": float(common * CELL_M2),
                "coverage": float(common / total),
                # 辅响应：年均扩张强度 ueii（%/年）
                "ueii": float((added - lost) * CELL_M2 / (common * CELL_M2 * years) * 100.0),
                # 主响应：该 500 m 格网在本时段是否发生新增建设（0/1），避免大量无变化格网稀释信号
                "growth_occurrence": 1.0 if added > 0 else 0.0,
            })
    if not records:
        return gpd.GeoDataFrame({"grid_id": [], "geometry": [], "area_m2": [], "common_m2": [],
                                 "coverage": [], "ueii": [], "growth_occurrence": []}, geometry="geometry")
    frame = gpd.GeoDataFrame(records, geometry="geometry")
    frame = frame[frame.coverage >= coverage_min].copy()
    return frame


def run_detector(ctx, years: list[int] | None = None) -> dict[str, Any]:
    from rs_urban.multiyear.trajectory import available_years

    settings = ctx.config.get("analysis", {})
    size_m = float(settings.get("grid_size_m", 500.0))
    coverage_min = float(settings.get("minimum_grid_coverage", 0.8))
    bins = int(settings.get("factor_bins", 5))
    permutations = int(settings.get("permutations", 199))
    seed = int(ctx.config.get("random_seed", 42))

    years = years or available_years(ctx)
    if len(years) < 2:
        raise ValueError("多期探测器至少需要两个年份的分类成果")
    crs, transform, width, height = _grid(ctx)
    district = _district(ctx, crs, transform, width, height)
    aoi = _valid_mask(ctx, crs, transform, width, height)
    cell_m = abs(float(transform.a))

    import geopandas as gpd

    boundary = gpd.read_file(ctx.data / "processed" / "boundaries" / "xindu_2021.gpkg",
                             layer="study_area").to_crs(crs)
    study_geom = boundary.geometry.union_all()

    maps = {year: _read_lulc(ctx, year, width, height) for year in years}
    codes = np.array([item["code"] for item in ctx.config["classes"]])
    common = aoi & district & np.isin(maps[years[0]], codes)
    for year in years[1:]:
        common &= np.isin(maps[year], codes)
    if not common.any():
        raise ValueError("多期分类之间没有共同有效像元。")

    terrain = _terrain_arrays(ctx, transform, crs, width, height, common)
    factor_names = list(TERRAIN_FACTORS) + list(BUILT_FACTORS)

    # 逐时段（1992-2002、2002-2015、2015-2021）执行地理探测器：5 层分位数离散化 + 199 次置换检验
    periods: list[dict[str, Any]] = []
    for first, second in zip(years, years[1:]):
        gap = second - first
        added = common & (maps[first] != 1) & (maps[second] == 1)
        lost = common & (maps[first] == 1) & (maps[second] != 1)
        table = _grid_table(study_geom, common, added, lost, transform, width, height,
                            size_m, gap, coverage_min)
        table = table.set_crs(crs)
        if table.empty:
            periods.append({"years": [first, second], "gap_years": gap, "status": "undefined",
                            "reason": "No grid cells pass coverage."})
            continue
        # 静态地形三因子（高程/坡度/TWI）+ 该时段起点年的动态建筑因子（距建筑距离/1 km 邻域占比）
        arrays = dict(terrain)
        arrays.update(_built_arrays(maps[first] == 1, cell_m))
        # 对 500 m 格网逐个求各因子均值，再调用 rs_urban.detector.detect 计算单因子 q 值、p 值与双因子交互
        grid = zonal_factors(table, arrays, transform, common, minimum_coverage=coverage_min)
        result = detect(grid, factor_names, bins=bins, permutations=permutations, seed=seed)
        # 主响应（PPT 展示口径）：格网是否发生新增（0/1），处理 500 m 尺度上大量“无变化”格网造成的零膨胀。
        occurrence_table = grid.copy()
        occurrence_table["ueii"] = grid["growth_occurrence"].to_numpy(dtype=float)
        result_occurrence = detect(occurrence_table, factor_names, bins=bins,
                                   permutations=permutations, seed=seed)
        periods.append({
            "years": [first, second],
            "gap_years": gap,
            "n": result.get("n"),
            "ueii_mean_pct_per_year": round(float(np.nanmean(grid["ueii"])), 4),
            "ueii_positive_share": round(float(np.mean(grid["ueii"] > 0)), 4),
            "detector": result,
            "detector_occurrence": result_occurrence,
        })

    report = {
        "status": "computed",
        "years": years,
        "grid_size_m": size_m,
        "minimum_grid_coverage": coverage_min,
        "factor_bins": bins,
        "permutations": permutations,
        "seed": seed,
        "factors": factor_names,
        "factor_sources": {
            "elevation/slope/twi": "DEM 派生（与 C 阶段同一套 _compute_terrain_arrays）",
            "built_distance": "时段起点分类栅格类别 1 的欧氏距离（m）",
            "built_share_1km": "时段起点 1 km 邻域内建设用地像元占比",
        },
        "periods": periods,
        "interpretation": (
            "GeoDetector 报告空间关联，不构成因果解释；q 在时段之间不可直接当趋势比较，"
            "因为响应与起点因子都会随时间变化。"
        ),
    }
    path = ctx.reports / "bcd" / "detector_multiperiod.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    report["report"] = str(path.relative_to(ctx.root))
    return report