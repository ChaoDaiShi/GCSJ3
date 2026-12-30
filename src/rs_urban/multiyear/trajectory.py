"""多期建设用地轨迹、扩张强度与重心分析。

设计原则：只依赖 ``outputs/rasters/lulc_{year}_final_30m.tif`` 与项目 30 m
网格，因此 1992/2021 今天就能跑，后续新增年份入库后自动纳入。分析口径：

- 面积表：区级与街镇级逐年建设用地（类别 1）面积，只统计项目网格与行政边界
  交集范围内的像元；
- 时段变化：相邻年份之间的新增/减少/稳定面积，扩张强度指数（年变化面积
  占期初建设用地面积的比例，%/a）与综合动态度；
- 轨迹：把逐年变化编码成 0/1 序列（0=非建设，1=建设），统计稳定建设、
  各时段新增、退出建设与始终非建设的面积；
- 重心与标准差椭圆：逐年建设用地像元质心与一、二阶标准差椭圆（UTM 公里），
  用于刻画扩张方向。

结果写入 ``reports/bcd/trajectory.json``；增减少的年份不会被插值补齐，
年份间隔在报告里显式记录，避免把不等间隔当成等间隔趋势。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import rasterio
from rasterio.features import rasterize
from scipy import ndimage

# 单个 30 m × 30 m 像元对应的面积（0.0009 km²）
CELL_KM2 = 900.0 / 1e6


def available_years(ctx) -> list[int]:
    """返回已存在最终分类栅格的年份（升序）。"""
    pattern = "lulc_*_final_30m.tif"
    years: list[int] = []
    for path in ctx.outputs.joinpath("rasters").glob(pattern):
        try:
            years.append(int(path.name.split("_")[1]))
        except (IndexError, ValueError):
            continue
    return sorted(set(years))


def _grid(ctx):
    with open(ctx.data / "processed" / "grids" / "grid_30m.json", "r", encoding="utf-8") as handle:
        grid = json.load(handle)
    return grid["crs"], rasterio.Affine.from_gdal(*grid["transform"]), int(grid["width"]), int(grid["height"])


def _read_lulc(ctx, year: int, width: int, height: int) -> np.ndarray:
    path = ctx.outputs / "rasters" / f"lulc_{year}_final_30m.tif"
    with rasterio.open(path) as src:
        data = src.read(1)
    if data.shape != (height, width):
        raise ValueError(f"{year} 年分类栅格与项目网格尺寸不一致")
    return data


def _boundary_masks(ctx, crs, transform, width, height) -> tuple[np.ndarray, list[tuple[str, str, np.ndarray]]]:
    """区界与街镇掩膜（栅格化）。"""
    import geopandas as gpd

    boundary = gpd.read_file(ctx.data / "processed" / "boundaries" / "source" / "xindu_2021_district.gpkg").to_crs(crs)
    district = rasterize([(geom, 1) for geom in boundary.geometry if geom is not None],
                         out_shape=(height, width), transform=transform, fill=0, dtype="uint8")
    townships = gpd.read_file(ctx.data / "processed" / "boundaries" / "source" / "xindu_2021_townships.gpkg").to_crs(crs)
    units: list[tuple[str, str, np.ndarray]] = []
    for _, row in townships.iterrows():
        if row.geometry is None or row.geometry.is_empty:
            continue
        mask = rasterize([(row.geometry, 1)], out_shape=(height, width), transform=transform,
                         fill=0, dtype="uint8")
        units.append((str(row.get("unit_id", "")), str(row.get("name", "")), mask.astype(bool)))
    return district.astype(bool), units


def _centroid_sde(mask: np.ndarray, transform) -> dict[str, Any]:
    """建设用地像元质心与标准差椭圆（公里，UTM）。"""
    rows, cols = np.nonzero(mask)
    if rows.size == 0:
        return {"centroid_x_km": None, "centroid_y_km": None, "area_km2": 0.0}
    # 把行列号通过仿射变换转成每个建设像元中心的 UTM 平面坐标（单位：米）
    xs = transform.c + (cols + 0.5) * transform.a
    ys = transform.f + (rows + 0.5) * transform.e
    # 质心坐标 = 所有建设像元坐标的均值，用于追踪城市建设重心往哪个方向迁移
    x_mean, y_mean = float(xs.mean()), float(ys.mean())
    # 对去中心化后的坐标求 2×2 协方差矩阵，特征值/特征向量决定标准差椭圆的长短轴与主方向
    cov = np.cov(np.vstack([xs - x_mean, ys - y_mean]))
    eigenvalues, eigenvectors = np.linalg.eigh(cov)
    order = np.argsort(eigenvalues)[::-1]
    eigenvalues = eigenvalues[order]
    major_vector = eigenvectors[:, order[0]]
    rotation_deg = float(np.degrees(np.arctan2(major_vector[1], major_vector[0])))
    return {
        "centroid_x_km": round(x_mean / 1000.0, 4),
        "centroid_y_km": round(y_mean / 1000.0, 4),
        # 2.4477 = sqrt(chi2(df=2, p=0.95))，表示覆盖约 95% 分布的标准差椭圆半轴长度（km）
        "sde_major_km": round(float(np.sqrt(eigenvalues[0])) * 2.4477 / 1000.0, 4),
        "sde_minor_km": round(float(np.sqrt(eigenvalues[1])) * 2.4477 / 1000.0, 4),
        "sde_rotation_deg": round(rotation_deg, 2),
        "area_km2": round(rows.size * CELL_KM2, 4),
    }


def _interval(first: np.ndarray, second: np.ndarray, years: list[int] | None) -> dict[str, Any]:
    """区间增减只在两期共同有效像元上统计，避免无效像元（0）被计入新增或减少。"""
    # 严格取两期均非 NoData 的共同有效区域，拆出新增（gain）、减少（loss）与持续保留（stable）
    valid = (first > 0) & (second > 0)
    gain = valid & (first != 1) & (second == 1)
    loss = valid & (first == 1) & (second != 1)
    stable = valid & (first == 1) & (second == 1)
    # 对新增建设像元做 8 邻域连通域标记，统计新增斑块个数和最大新增斑块面积（区分连片扩张 vs 碎化填充）
    new_patch_sizes: list[int] = []
    if gain.any():
        labels, count = ndimage.label(gain, structure=np.ones((3, 3), dtype="uint8"))
        if count:
            new_patch_sizes = [int(size) for size in np.bincount(labels.ravel())[1:].tolist()]
    old_built = int(np.count_nonzero((first == 1) & valid))
    return {
        "years": years,
        "gap_years": None,  # 由调用方填
        "stable_built_km2": round(float(np.count_nonzero(stable)) * CELL_KM2, 4),
        "gain_km2": round(float(np.count_nonzero(gain)) * CELL_KM2, 4),
        "loss_km2": round(float(np.count_nonzero(loss)) * CELL_KM2, 4),
        "new_patches": len(new_patch_sizes),
        "mean_new_patch_km2": round(float(np.mean(new_patch_sizes)) * CELL_KM2, 4) if new_patch_sizes else 0.0,
        "largest_new_patch_km2": round(float(max(new_patch_sizes)) * CELL_KM2, 4) if new_patch_sizes else 0.0,
        "old_built_area_km2": round(old_built * CELL_KM2, 4),
    }


def run_trajectory(ctx, years: list[int] | None = None) -> dict[str, Any]:
    years = years or available_years(ctx)
    if len(years) < 2:
        raise ValueError("轨迹分析至少需要两个年份的分类成果")
    crs, transform, width, height = _grid(ctx)
    district, units = _boundary_masks(ctx, crs, transform, width, height)

    per_year: list[dict[str, Any]] = []
    arrays: dict[int, np.ndarray] = {}
    for year in years:
        lulc = _read_lulc(ctx, year, width, height)
        arrays[year] = lulc
        built = (lulc == 1) & district
        geometry = _centroid_sde(built, transform)
        per_year.append({
            "year": year,
            "built_km2": round(float(np.count_nonzero(built)) * CELL_KM2, 4),
            **geometry,
        })

    # 2. 按相邻时间段（如 1992-2002、2002-2015、2015-2021）计算年均扩张强度（LEI）与综合动态度
    intervals: list[dict[str, Any]] = []
    for first_year, second_year in zip(years, years[1:]):
        item = _interval(arrays[first_year], arrays[second_year], None)  # type: ignore[arg-type]
        item["years"] = [first_year, second_year]
        item["gap_years"] = second_year - first_year
        start = next(row["built_km2"] for row in per_year if row["year"] == first_year)
        if start > 0:
            # 扩张强度 = 新增面积 / 期初建成面积 / 间隔年数 × 100%（把不同年份间隔折算到每年）
            item["expansion_intensity_pct_per_year"] = round(
                item["gain_km2"] / start * 100.0 / (second_year - first_year), 4)
            # 综合动态度同时计入新增和转出，反映该时段建设用地边界的活跃程度
            item["dynamic_degree_pct_per_year"] = round(
                (item["gain_km2"] + item["loss_km2"]) / start * 100.0 / (second_year - first_year), 4)
        intervals.append(item)

    # 3. 逐像元轨迹位串编码：每个时段占 1 个二进制位（1=该期末为建设用地），便于统计各期新增与稳定建设
    trajectory_code = np.zeros((height, width), dtype="uint8")
    for index, (first_year, second_year) in enumerate(zip(years, years[1:])):
        trajectory_code |= (arrays[second_year] == 1).astype("uint8") << index
    trajectory_counts: dict[str, int] = {}
    for code in np.unique(trajectory_code[district]):
        count = int(np.count_nonzero((trajectory_code == code) & district))
        if count == 0:
            continue
        trajectory_counts[format(int(code), f"0{len(years) - 1}b")] = count

    # 4. 下沉到 9 个街镇尺度，逐镇输出四期建成面积与各区间增速
    township_rows: list[dict[str, Any]] = []
    for unit_id, name, mask in units:
        series: list[dict[str, Any]] = []
        for year in years:
            built = (arrays[year] == 1) & mask
            series.append({"year": year, "built_km2": round(float(np.count_nonzero(built)) * CELL_KM2, 4)})
        growth = []
        for first, second in zip(series, series[1:]):
            delta = second["built_km2"] - first["built_km2"]
            growth.append({
                "years": [first["year"], second["year"]],
                "delta_km2": round(delta, 4),
                "rate_pct_per_year": round(delta / first["built_km2"] * 100.0 / (second["year"] - first["year"]), 4)
                if first["built_km2"] > 0 else None,
            })
        township_rows.append({"unit_id": unit_id, "name": name, "series": series, "growth": growth})

    report = {
        "years": years,
        "method": "分类成果逐期统计；面积按 30 m 像元 0.0009 km² 计；重心与 SDE 为 UTM 公里坐标",
        "district": per_year,
        "intervals": intervals,
        "trajectories": {
            "legend": "每时段一位，从左到右依次对应相邻年份（1=该期末为建设用地）",
            "codes": trajectory_counts,
        },
        "townships": township_rows,
    }
    path = ctx.reports / "bcd" / "trajectory.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    report["report"] = str(path.relative_to(ctx.root))
    return report