"""在冻结的训练区筛选高校公开产品支持的候选点，供 QGIS 同期判读。"""

import argparse
import json
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio as rio
from rasterio.enums import Resampling
from rasterio.merge import merge
from rasterio.warp import transform_bounds
from scipy import ndimage as ndi

from rs_urban.config import add_common_args, load_context
from rs_urban.impervious.inputs import grid_from_aoi, read_category, warp, write_tif
from rs_urban.impervious.labels import sample_patches
from rs_urban.impervious.models import predictors
from rs_urban.impervious.workflow import json_out, points, sha, write_layer

SOURCE_DOIS = {
    "GISA-new": "10.5281/zenodo.14848113",
    "CACD-v1": "10.5281/zenodo.16927779",
    "PDLC": "10.5281/zenodo.17231974",
    "CLCD": "10.5281/zenodo.15853565",
}


def pdlc_fractions(paths, grid):
    """先拼接同济大学 2 m 类别图块，再按 30 m 格内面积聚合指示层。"""
    extent = rio.transform.array_bounds(grid["height"], grid["width"], grid["transform"])
    left, bottom, right, top = transform_bounds(grid["crs"], "EPSG:4326", *extent)
    # 截取边界略向外扩展，避免边缘格仅有部分来源覆盖。
    window = (left-.001, bottom-.001, right+.001, top+.001)
    mosaic, transform = merge(paths, bounds=window, nodata=0)
    raw = mosaic[0]
    # 0 是无覆盖。聚合时分母包含 0，单独记录有类别的实际覆盖比例。
    def fraction(condition):
        values = warp(condition.astype("uint8"), transform, "EPSG:4326", grid,
                      Resampling.average, 255, "float32")
        values[values == 255] = 0
        return values

    return np.stack([fraction((raw == 4) | (raw == 5)), fraction(raw == 3),
                     fraction((raw >= 1) & (raw <= 6))])


def suggested_codes(year, gisa, crop, clcd, fractions=None):
    """GISA-new 记录首次出现年份。观测当年首次出现的像元不进入候选库。"""
    cutoff = {1992: 10, 2021: 39}[year]
    built = (gisa > 0) & (gisa < cutoff) & (crop == 0) & (clcd == 8)
    field = ((gisa == 0) | ((gisa > cutoff) & (gisa <= 39))) & (crop == 1) & (clcd == 1)
    if year == 2021:
        hard_surface, cropland, covered = fractions
        built &= (hard_surface >= .8) & (covered >= .99)
        field &= (cropland >= .8) & (covered >= .99)
    return np.where(built, 1, np.where(field, 2, 0)).astype("uint8")


def export_candidates(data, batch, output):
    frozen = json.loads((batch/"preparation.json").read_text(encoding="utf8"))
    for filename, digest in frozen["frozen_sha256"].items():
        if sha(batch/filename) != digest:
            raise ValueError(f"冻结样本发生变化：{filename}")
    settings = frozen["parameters"]
    source = data/"raw/reference_maps/raster/university"
    grid, study = grid_from_aoi(data/"processed/grids/aoi_30m.tif")
    with rio.open(batch/"spatial_split.tif") as ds:
        training = ds.read(1) == 1
    size = settings["block_pixels"]
    width = 1 + (grid["width"] - 1) // size
    gisa_file = source/"xindu_GISA_new_1972_2021_40N_100E.tif"
    gisa = read_category(gisa_file, grid)
    tiles = [source/f"PDLC-2021-{tile}.tif" for tile in (200, 1501, 1514)]
    fractions = pdlc_fractions(tiles, grid)
    output.mkdir(parents=True, exist_ok=False)
    write_tif(output/"pdlc_fractions.tif", np.where(study[None], fractions, -1), grid, -1,
              ("roads_and_built", "cropland", "coverage"))
    sources = [gisa_file, *tiles]
    report = {}
    for year in (1992, 2021):
        crop_file = source/f"xindu_CACD-v1-{year}.tif"
        clcd_file = data/settings["labels"][f"clcd_{year}"]["path"]
        sources.extend([crop_file, clcd_file])
        clcd = read_category(clcd_file, grid)
        # CACD 的 0 表示非耕地，是有效值。源数据的 3 表示缺测。
        with rio.open(crop_file) as ds:
            crop = warp(ds.read(1), ds.transform, ds.crs, grid, Resampling.nearest, 3)
        proposed = suggested_codes(year, gisa, crop, clcd, fractions)
        with rio.open(batch/f"landsat_sr_{year}.tif") as ds:
            sr = ds.read()
        with rio.open(batch/f"qa_valid_{year}.tif") as ds:
            basic, _, valid = predictors(sr, ds.read(1) == 1)
        # 先剔除隔离带和留出块，原有训练点及困难点的 3×3 邻域也不重复抽。
        occupied = np.zeros_like(study)
        for file, layer in (("weak_training.gpkg", f"weak_{year}"),
                            ("review_points.gpkg", f"training_difficult_{year}")):
            existing = gpd.read_file(batch/file, layer=layer)
            occupied[existing.row, existing.col] = True
        eligible = training & valid & ~ndi.binary_dilation(occupied, structure=np.ones((3, 3)))
        # 斑块编号先按原始地图共识确定，不能因分块或掩膜造成虚假的新斑块。
        picks = sample_patches(np.where(study, proposed, 0), eligible, cap=3,
                               seed=settings["seed"] + year, spacing=3)
        rows, cols, patches = np.array(picks, dtype=int).reshape(-1, 3).T
        at = (rows, cols)
        codes = proposed[at]
        values = dict(year=year, scene_date=settings["scenes"][str(year)]["date"],
                      suggested=codes, block_id=(rows // size)*width + cols // size,
                      patch_id=patches, gisa_code=gisa[at], cacd=crop[at], clcd=clcd[at],
                      bsi=basic[:, :, 9][at], ndvi=basic[:, :, 6][at],
                      source="GISA-new,CACD-v1,CLCD" + (",PDLC" if year == 2021 else ""))
        if year == 2021:
            values.update(pdlc_built=fractions[0][at], pdlc_crop=fractions[1][at],
                          pdlc_cover=fractions[2][at])
        frame = points(zip(rows, cols), grid, **values)
        frame["review_code"] = pd.array([None] * len(frame), dtype="Int32")
        frame["evidence"] = ""
        write_layer(frame, output/"university_candidates.gpkg", f"candidates_{year}")
        report[year] = dict(impervious=int((codes == 1).sum()), cropland=int((codes == 2).sum()),
                            blocks=int(frame.block_id.nunique()), patches=int(frame.patch_id.nunique()))
    evidence = dict(years=report, status="pending_interpretation", batch=batch.name,
                    sources=SOURCE_DOIS, crs=str(grid["crs"]), patch_cap=3,
                    split_sha256=sha(batch/"spatial_split.tif"),
                    source_sha256={item.name: sha(item) for item in sources},
                    pdlc_full_coverage_ratio=float((fractions[2][study] >= .99).mean()))
    json_out(output/"audit.json", evidence)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    add_common_args(parser)
    parser.add_argument("--batch", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    ctx = load_context(args.config, args.env_file)
    print(export_candidates(ctx.data, args.batch, args.out))
