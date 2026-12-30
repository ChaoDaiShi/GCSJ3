"""发布新都图集。报告、对照实验和区位资料分别保留自己的空间和样本口径。"""
from __future__ import annotations

import argparse
import csv
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree
from zipfile import ZipFile

import geopandas as gpd
from pyproj import Transformer
from shapely.geometry import box

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from rs_urban.config import add_common_args, load_context
from rs_urban.enhance import digest, write_json
from rs_urban.publish import publish_archive
from import_reference import CANDIDATE, CITY, HISTORY, POINTS
from atlas_landsat import render_windows
from atlas_figures import render_figures

LOCAL = "EPSG:32648"
MULTIYEAR_REQUIRED_KEYS = ("years", "district", "townships", "lst", "detector")
FACTOR_LABELS = {
    "elevation": "高程",
    "slope": "坡度",
    "twi": "地形湿度指数",
    "built_distance": "距建设用地",
    "built_share_1km": "邻域建设占比",
}
INTERACTION_LABELS = {
    "bivariate_enhance": "双因子增强",
    "nonlinear_enhance": "非线性增强",
    "independent": "独立",
    "weaken_nonlinear": "非线性减弱",
    "weaken_single": "单因子减弱",
}


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def polygons(geometry, tolerance):
    """存米制坐标，保留所有面和内部孔洞。制图区显示简化不参与统计。"""
    simple = geometry.simplify(tolerance, preserve_topology=True)
    parts = simple.geoms if simple.geom_type == "MultiPolygon" else [simple]
    return [[[[round(x), round(y)] for x, y in ring.coords]
             for ring in [poly.exterior, *poly.interiors]] for poly in parts]


def places(path, bounds):
    xmin, ymin, xmax, ymax = bounds
    transform = Transformer.from_crs("EPSG:4326", LOCAL, always_xy=True)
    with ZipFile(path) as archive, archive.open("SiChuan.kml") as stream:
        points = []
        date = None
        for _, elem in ElementTree.iterparse(stream):
            if elem.tag.endswith("}description") and "版本" in (elem.text or ""):
                match = re.search(r"版本:\s*(\d{4}-\d{2}-\d{2})", elem.text)
                if match:
                    date = match[1]
            if not elem.tag.endswith("}Placemark"):
                continue
            coords = elem.findtext("{*}Point/{*}coordinates")
            if coords:
                lon, lat = map(float, coords.split(",")[:2])
                if xmin <= lon <= xmax and ymin <= lat <= ymax:
                    x, y = transform.transform(lon, lat)
                    kind = elem.findtext("{*}styleUrl").split(":")[-1]
                    points.append([round(x), round(y), elem.findtext("{*}name"), kind])
            elem.clear()
    if not date or not points:
        raise ValueError("四川地名点缺失版本或研究窗口内点位")
    return date, points


def geography(data):
    with (data / "catalog/atlas_sources.csv").open(encoding="utf-8-sig") as f:
        files = list(csv.DictReader(f))
    originals = {}
    for record in files:
        if digest(data / record["file_path"]) != record["file_sha256"]:
            raise ValueError(f"原始文件与登记不一致：{record['file_path']}")
        originals[record["archive"]] = record["archive_sha256"]

    counties = gpd.read_file(data / HISTORY / "1990年县级区划矢量数据.shp")
    second = gpd.read_file(data / CANDIDATE / "counties_china.shp",
                           encoding="gb18030", where="ADCODE99 = 510125")
    city = gpd.read_file(data / CITY / "成都市_510100.shp")
    first = counties.loc[counties.CODE1990 == 510125]
    if not (len(first) == len(second) == len(city) == 1 and
            first.iloc[0].COUNTY_CN == second.iloc[0].LAST_NAME9 == "新都县" and
            str(city.iloc[0].code) == "510100" and int(city.iloc[0].year) == 2023):
        raise ValueError("未找到唯一的新都县或成都市记录")
    for frame in (first, second, city):
        if frame.crs.to_epsg() != 4326 or not frame.geometry.is_valid.all():
            raise ValueError("请核实参考面坐标与几何")
    area = first.geometry.iloc[0].union(second.geometry.iloc[0])
    x1, y1, x2, y2 = area.bounds
    window = (x1 - .02, y1 - .02, x2 + .02, y2 + .02)
    version, points = places(data / POINTS / "SiChuan.kmz", window)
    # 两份候选县界和地名点有各自的资料年份。严禁按旧点名关联 2021 年街镇值。
    historical = first.to_crs(LOCAL).geometry.iloc[0]
    other = second.to_crs(LOCAL).geometry.iloc[0]
    chengdu = city.to_crs(LOCAL).geometry.iloc[0]
    local = counties.loc[counties.geometry.intersects(box(*window)) & (counties.CODE1990 != 510125)]
    neighbors = [{"name": row.COUNTY_CN, "geometry": polygons(row.geometry, 45)}
                 for row in local.to_crs(LOCAL).itertuples()]
    # 地名点的 2 km 正方格频数只描述当前地图版本的记录密度。
    size = 2000
    bins = Counter((x // size, y // size) for x, y, _, _ in points)
    return {
        "crs": LOCAL, "version": version, "window": window, "points": points,
        "cell_m": size, "counts": [[(x + .5) * size, (y + .5) * size, n]
                                    for (x, y), n in sorted(bins.items())],
        "city": polygons(chengdu, 95), "city_year": int(city.iloc[0].year),
        "county": polygons(historical, 25), "county_year_field": int(first.iloc[0].YEAR),
        "candidate": polygons(other, 25), "neighbors": neighbors,
        "archives": originals, "file_count": len(files),
    }


def report_tables(docs, district):
    """从受版本管理的两份实景报告取数，缺测列保持空值。"""
    methods = docs / "17-classification-comparison.md"
    text = methods.read_text(encoding="utf-8")
    grids = []
    for line in text.splitlines():
        if not re.match(r"^\| (1992|2021)／\d+ m \|", line):
            continue
        grid, sample, *values, f1 = [part.strip() for part in line.strip("|").split("|")]
        year, meters = map(int, re.findall(r"\d+", grid))
        groups, pixels = map(int, sample.replace(",", "").split("／"))
        scores = [None if value == "—" else float(value.removesuffix("%")) for value in values]
        if len(scores) != 4 or any(s is not None and not 0 <= s <= 100 for s in scores):
            raise ValueError(f"需核对方法对照行：{line}")
        grids.append(dict(year=year, meters=meters, groups=groups, pixels=pixels, scores=scores,
                          built_f1=float(f1)))
    if [(g["year"], g["meters"]) for g in grids] != [(1992, 30), (2021, 30), (2021, 15)]:
        raise ValueError("缺少实景方法对照网格")
    compared = re.search(
        r"两版共用 ([\d.]+) km² 可比范围。新算法计算的建设用地净增 \*\*([\d.]+) km²\*\*，"
        r"旧交付为 \*\*([\d.]+) km²\*\*，差 \*\*([\d.]+) km²", text)
    if not compared:
        raise ValueError("缺少面积对照记录")
    area, new, old, delta = map(float, compared.groups())
    if (area != district["comparable_area_km2"] or old != district["net_km2"]
            or not math.isclose(delta, new - old, abs_tol=1e-6)):
        raise ValueError("两份报告的区级面积口径不一致")
    weak = docs / "18-impervious-label-first.md"
    binary = []
    for line in weak.read_text(encoding="utf-8").splitlines():
        if not re.match(r"^\| (A |B2 |C |D |E ).*?\| [\d,]+ / ", line):
            continue
        model, a, b, cover = [part.strip() for part in line.strip("|").split("|")]
        counts = [list(map(int, cell.replace(",", "").split(" / "))) for cell in (a, b)]
        binary.append(dict(model=model, counts=counts, coverage=float(cover.rstrip("%"))))
    if len(binary) != 5:
        raise ValueError("不透水面对照表不完整")
    return {"grids": grids, "new_net": new, "difference": delta, "weak": binary,
            "references": {f.name: digest(f) for f in (methods, weak)}}


def _assert_finite(value, path="$"):
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError(f"多期分析数据含非有限数值：{path}={value}")
    if isinstance(value, dict):
        for key, item in value.items():
            _assert_finite(item, f"{path}.{key}")
    elif isinstance(value, list):
        for idx, item in enumerate(value):
            _assert_finite(item, f"{path}[{idx}]")


def _extract_multiyear_data(path: Path) -> dict:
    raw = read_json(path)
    data = raw["data"] if isinstance(raw, dict) and "data" in raw and isinstance(raw["data"], dict) else raw
    if not isinstance(data, dict) or any(key not in data for key in MULTIYEAR_REQUIRED_KEYS):
        raise ValueError(f"多期分析 JSON 缺少必要字段：{path}")
    _assert_finite(data)
    return data


def assemble_multiyear(traj: dict, lst: dict, det: dict, stats: dict | None = None) -> dict:
    """由 reports/bcd 三份多期报告组装前端 MultiYearData 结构。"""
    years = [int(y) for y in traj["years"]]
    elapsed = years[-1] - years[0]
    first_built = float(traj["district"][0]["built_km2"])
    last_built = float(traj["district"][-1]["built_km2"])
    annual_growth = ((last_built / first_built) ** (1 / elapsed) - 1) * 100 if first_built > 0 and elapsed > 0 else 0.0
    area_map = {str(r["unit_id"]): float(r["total_area_km2"]) for r in (stats or {}).get("townships_summary", [])}

    district_series = [
        {
            "year": int(row["year"]),
            "built_km2": round(float(row["built_km2"]), 2),
            "centroid_east_km": round(float(row["centroid_x_km"]), 2),
            "centroid_north_km": round(float(row["centroid_y_km"]), 2),
            "sde_major_km": round(float(row["sde_major_km"]), 2),
            "sde_minor_km": round(float(row["sde_minor_km"]), 2),
        }
        for row in traj["district"]
    ]
    intervals = [
        {
            "from": int(iv["years"][0]),
            "to": int(iv["years"][1]),
            "gap_years": int(iv["gap_years"]),
            "gain_km2": round(float(iv["gain_km2"]), 2),
            "loss_km2": round(float(iv["loss_km2"]), 2),
            "net_km2": round(float(iv["gain_km2"]) - float(iv["loss_km2"]), 2),
            "expansion_intensity_pct_per_year": round(float(iv["expansion_intensity_pct_per_year"]), 2),
            "new_patches": int(iv["new_patches"]),
            "largest_new_patch_km2": round(float(iv["largest_new_patch_km2"]), 2),
        }
        for iv in traj["intervals"]
    ]

    townships = []
    for row in traj["townships"]:
        built = {str(int(s["year"])): round(float(s["built_km2"]), 2) for s in row["series"]}
        growth = [
            {"from": int(g["years"][0]), "to": int(g["years"][1]), "delta_km2": round(float(g["delta_km2"]), 2)}
            for g in row["growth"]
        ]
        unit_id = str(row["unit_id"])
        townships.append({
            "unit_id": unit_id,
            "name": row["name"],
            "total_area_km2": round(area_map.get(unit_id, 0.0), 2),
            "built": built,
            "net_km2": round(float(row["series"][-1]["built_km2"]) - float(row["series"][0]["built_km2"]), 2),
            "growth": growth,
        })
    townships.sort(key=lambda item: item["net_km2"], reverse=True)

    lst_years = [
        {
            "year": int(row["year"]),
            "suhi_c": round(float(row["suhi_c"]), 2),
            "urban_mean_c": round(float(row["urban_mean_c"]), 2),
            "rural_mean_c": round(float(row["rural_mean_c"]), 2),
            "urban_hot_fraction": round(float(row.get("urban_hot_fraction_1p5sd", row.get("urban_hot_fraction"))), 3),
            "scene_id": row.get("scene") or row.get("scene_id") or "",
        }
        for row in lst["years"]
    ]

    det_periods = []
    for period in det.get("periods", []):
        source = period.get("detector_occurrence") or period.get("detector") or {}
        factors = sorted(
            [
                {"key": f["factor"], "q": round(float(f["q"]), 3), "p": round(float(f["p_permutation"]), 3)}
                for f in source.get("factors", [])
            ],
            key=lambda item: item["q"],
            reverse=True,
        )
        interactions = sorted(
            [
                {
                    "first": item["first"],
                    "second": item["second"],
                    "q": round(float(item["q"]), 3),
                    "type": INTERACTION_LABELS.get(item.get("type", ""), item.get("type", "")),
                }
                for item in source.get("interactions", [])
            ],
            key=lambda item: item["q"],
            reverse=True,
        )[:3]
        det_periods.append({
            "from": int(period["years"][0]),
            "to": int(period["years"][1]),
            "n": int(source.get("n", period.get("n", 0))),
            "factors": factors,
            "interactions": interactions,
        })

    data = {
        "years": years,
        "grid_m": 30,
        "district": {
            "series": district_series,
            "intervals": intervals,
            "elapsed_years": elapsed,
            "net_added_km2": round(last_built - first_built, 2),
            "annual_growth_pct": round(annual_growth, 2),
        },
        "townships": townships,
        "lst": {
            "years": lst_years,
            "note": "单通道法反演（L5 TM 热红外 / L8 TIRS），官方 ST 产品在本区有效像元不足一成，交叉核验偏差约 −1.7 ~ −3.1 °C。",
        },
        "detector": {
            "factors": [{"key": key, "label": FACTOR_LABELS.get(key, key)} for key in det.get("factors", [])],
            "periods": det_periods,
            "note": f"{int(det.get('grid_size_m', 500))} m 格网、分位 {int(det.get('factor_bins', 5))} 层、"
                    f"{int(det.get('permutations', 199))} 次置换；响应为“该格网是否新增建设用地”（0/1），已避免零膨胀影响。",
        },
        "notes": {
            "quality": [
                "1992/2021：QGIS 人工判读样本 + 随机森林（300 棵树）。",
                "2002/2015：由 1992/2021 模型迁移生成的伪标签样本，留出 OA 80.0% / 94.4%，属自洽精度。",
                "2010 年影像雪盖占比 99.98%，该期作废，不进入统计。",
            ],
            "footnote": "面积按 30 m 像元（0.0009 km²）逐期统计；分期增减按两期共同有效像元统计；重心与标准差椭圆为 UTM 48N 公里坐标。",
        },
        "source_note": "由 reports/bcd/{trajectory,lst_summary,detector_multiperiod}.json 组装",
    }
    _assert_finite(data)
    return data


def load_multiyear(ctx, explicit_path: Path | None = None, api_root: Path | None = None) -> dict | None:
    """按优先级查找或组装多期演变数据；缺失时返回 None 并在 manifest 标注 not_available。"""
    if explicit_path is not None:
        return _extract_multiyear_data(explicit_path)

    bcd = ctx.reports / "bcd"
    for name in ("multiyear.json", "multip_year_analysis.json"):
        candidate = bcd / name
        if candidate.is_file():
            return _extract_multiyear_data(candidate)

    traj_path, lst_path, det_path = bcd / "trajectory.json", bcd / "lst_summary.json", bcd / "detector_multiperiod.json"
    if traj_path.is_file() and lst_path.is_file() and det_path.is_file():
        stats_path = ctx.reports / "analysis/statistics.json"
        stats = read_json(stats_path) if stats_path.is_file() else None
        return assemble_multiyear(read_json(traj_path), read_json(lst_path), read_json(det_path), stats)

    if api_root is not None:
        manifest_path = api_root / "manifest.json"
        if manifest_path.is_file():
            previous = read_json(manifest_path)
            entry = previous.get("resources", {}).get("multiyear", {})
            rel = entry.get("path")
            if entry.get("status") == "ready" and rel and (api_root / rel).is_file():
                return _extract_multiyear_data(api_root / rel)

    return None


def publish_multiyear(api_root: Path, run_id: str, data: dict | None) -> str:
    """写入 runs/<run_id>/multiyear.json（或标记 not_available）并原子更新 manifest.json。"""
    manifest_path = api_root / "manifest.json"
    manifest = read_json(manifest_path)
    if data is not None:
        _assert_finite(data)
        rel_path = f"runs/{run_id}/multiyear.json"
        write_json(api_root / rel_path, {"run_id": run_id, "data": data})
        manifest["resources"]["multiyear"] = {"status": "ready", "path": rel_path, "reason": None}
        status = "ready"
    else:
        manifest["resources"]["multiyear"] = {"status": "not_available", "path": None, "reason": "missing_input"}
        status = "not_available"
    tmp_path = api_root / f".manifest-{run_id}.json"
    write_json(tmp_path, manifest)
    tmp_path.replace(manifest_path)
    return status


def build_atlas(ctx):
    district = read_json(ctx.reports / "analysis/statistics.json")["district_summary"]
    scenes = []
    for year in ctx.config["years"]:
        scene = read_json(ctx.reports / f"data/preprocess_{year}.json")
        training = read_json(ctx.reports / f"accuracy/training_{year}.json")
        scenes.append({**scene, "training_pixels": training["num_training_pixels"],
                       "features": training["feature_names"]})
    return {"geo": geography(ctx.data), "scenes": scenes,
            "experiments": report_tables(ctx.root / "docs", district)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    add_common_args(parser)
    parser.add_argument("--out", type=Path, default=ROOT / "outputs/atlas")
    parser.add_argument("--multiyear", type=Path, default=None,
                        help="可选：指定 multip_year_analysis.json 或 multiyear.json 路径")
    args = parser.parse_args()
    context = load_context(args.config, args.env_file)
    api_root = args.out / "api/v1"
    multiyear = load_multiyear(context, args.multiyear, api_root=api_root)
    atlas = build_atlas(context)
    def render(stage, private):
        atlas["landsat"] = render_windows(context, stage, private)
        render_figures(context, atlas, stage, private)
        return atlas

    batch = publish_archive(context, api_root, args.out / "database", atlas_builder=render)
    multiyear_status = publish_multiyear(api_root, batch, multiyear)
    print(f"Published {batch}: {len(atlas['geo']['points'])} places, "
          f"{len(atlas['geo']['counts'])} occupied cells, {len(atlas['experiments']['grids'])} evaluations, "
          f"multiyear={multiyear_status}")
