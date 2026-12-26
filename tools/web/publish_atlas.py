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
from rs_urban.enhance import digest
from rs_urban.publish import publish_archive
from import_reference import CANDIDATE, CITY, HISTORY, POINTS
from atlas_landsat import render_windows
from atlas_figures import render_figures

LOCAL = "EPSG:32648"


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
    args = parser.parse_args()
    context = load_context(args.config, args.env_file)
    atlas = build_atlas(context)
    def render(stage, private):
        atlas["landsat"] = render_windows(context, stage, private)
        render_figures(context, atlas, stage, private)
        return atlas

    batch = publish_archive(context, args.out / "api/v1", args.out / "database", atlas_builder=render)
    print(f"Published {batch}: {len(atlas['geo']['points'])} places, "
          f"{len(atlas['geo']['counts'])} occupied cells, {len(atlas['experiments']['grids'])} evaluations")
