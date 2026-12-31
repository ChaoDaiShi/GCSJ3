"""使用高校公开产品生成供人工复核的补样建议，候选库与正式训练集分别保存。"""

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
    """拼接高分辨率切片，计算每个目标格内硬化面、耕地及已知地类的面积比例。"""
    extent = rio.transform.array_bounds(grid["height"], grid["width"], grid["transform"])
    left, bottom, right, top = transform_bounds(grid["crs"], "EPSG:4326", *extent)
    window = (left-.001, bottom-.001, right+.001, top+.001)
    mosaic, transform = merge(paths, bounds=window, nodata=0)
    raw = mosaic[0]
    def fraction(condition):
        """将满足条件的源像元标为 1，按覆盖面积聚合到目标网格。"""
        values = warp(condition.astype("uint8"), transform, "EPSG:4326", grid,
                      Resampling.average, 255, "float32")
        values[values == 255] = 0
        return values

    return np.stack([fraction((raw == 4) | (raw == 5)), fraction(raw == 3),
                     fraction((raw >= 1) & (raw <= 6))])


def suggested_codes(year, gisa, crop, clcd, fractions=None):
    """按目标年筛选既有硬化面或耕地。返回 1 表示不透水建议，2 表示耕地建议，0 表示暂不采用。"""
    cutoff = {1992: 10, 2021: 39}[year]
    # 只有在目标年前已检出，且 CLCD 支持不透水、CACD 排除耕地时才保留正例建议。
    built = (gisa > 0) & (gisa < cutoff) & (crop == 0) & (clcd == 8)
    # 两份同期产品都支持耕地，并且截至观测年没有检出硬化面。目标年首次检出的点两边都不用。
    field = ((gisa == 0) | ((gisa > cutoff) & (gisa <= 39))) & (crop == 1) & (clcd == 1)
    if year == 2021:
        hard_surface, cropland, covered = fractions
        built &= (hard_surface >= .8) & (covered >= .99)
        field &= (cropland >= .8) & (covered >= .99)
    return np.where(built, 1, np.where(field, 2, 0)).astype("uint8")


def export_candidates(data, batch, output):
    """在冻结训练区内避开已有点及其邻域，输出候选图层和数据来源核查记录。"""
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
        with rio.open(crop_file) as ds:
            crop = warp(ds.read(1), ds.transform, ds.crs, grid, Resampling.nearest, 3)
        proposed = suggested_codes(year, gisa, crop, clcd, fractions)
        with rio.open(batch/f"landsat_sr_{year}.tif") as ds:
            sr = ds.read()
        with rio.open(batch/f"qa_valid_{year}.tif") as ds:
            basic, _, valid = predictors(sr, ds.read(1) == 1)
        occupied = np.zeros_like(study)
        for file, layer in (("weak_training.gpkg", f"weak_{year}"),
                            ("review_points.gpkg", f"training_difficult_{year}")):
            existing = gpd.read_file(batch/file, layer=layer)
            occupied[existing.row, existing.col] = True
        # 排除已有点及周围八个格子，防止补充候选与既有训练证据重复。
        eligible = training & valid & ~ndi.binary_dilation(occupied, structure=np.ones((3, 3)))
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
