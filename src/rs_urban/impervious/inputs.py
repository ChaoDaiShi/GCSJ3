"""将参考产品和指定日期的 Landsat 观测组织成同一像元网格。"""

import math
from pathlib import Path

import numpy as np
import rasterio as rio
from rasterio.enums import Resampling
from rasterio.windows import Window, from_bounds
from rasterio.warp import reproject, transform_bounds

from rs_urban.preprocess import (mask_qa_pixel, mask_qa_radsat,
                                 parse_mtl_metadata)

WORLDCOVER_CODES = (10, 20, 30, 40, 50, 60, 70, 80, 90, 95, 100)
GLC_CODES = (10, 11, 12, 20, 51, 52, 61, 62, 71, 72, 81, 82, 91, 92,
             120, 121, 122, 130, 140, 150, 152, 153, 181, 182, 183, 184,
             185, 186, 187, 190, 200, 201, 202, 210, 220)
SOURCE_CODES = {"clcd": (8, range(1, 10)), "glc": (190, GLC_CODES)}


def write_tif(path, data, grid, nodata, names=()):
    """将单层或多层数组写为带投影的 GeoTIFF，同时保存缺测值和可选的波段说明。"""
    values = data[None] if data.ndim == 2 else data
    with rio.open(path, "w", driver="GTiff", height=grid["height"], width=grid["width"],
                  crs=grid["crs"], transform=grid["transform"], dtype=data.dtype,
                  count=len(values), nodata=nodata, compress="deflate", tiled=True) as ds:
        ds.write(values)
        for i, name in enumerate(names, 1):
            ds.set_band_description(i, name)


def grid_from_aoi(path):
    """从研究区掩膜提取目标网格参数，同时返回区内像元的布尔数组。"""
    with rio.open(path) as ds:
        return dict(height=ds.height, width=ds.width, crs=ds.crs, transform=ds.transform), ds.read(1) == 1


def subset(ds, grid, band=1):
    """在目标范围外再读两格，为重投影提供边界像元并返回窗口的空间参考。"""
    bounds = rio.transform.array_bounds(grid["height"], grid["width"], grid["transform"])
    projected = transform_bounds(grid["crs"], ds.crs, *bounds)
    window = from_bounds(*projected, transform=ds.transform)
    left, top = max(0, math.floor(window.col_off) - 2), max(0, math.floor(window.row_off) - 2)
    right = min(ds.width, math.ceil(window.col_off + window.width) + 2)
    bottom = min(ds.height, math.ceil(window.row_off + window.height) + 2)
    if right <= left or bottom <= top:
        raise ValueError(f"输入图层不覆盖研究区：{ds.name}")
    win = Window(left, top, right-left, bottom-top)
    return ds.read(band, window=win, masked=True), ds.window_transform(win), ds.crs


def warp(array, transform, crs, grid, resampling, nodata, dtype=None):
    """按调用方选择的插值方式和无数据值，将输入数组转换到公共网格。"""
    dst = np.full((grid["height"], grid["width"]), nodata, dtype=dtype or array.dtype)
    reproject(array, dst, src_transform=transform, src_crs=crs, src_nodata=nodata,
              dst_transform=grid["transform"], dst_crs=grid["crs"],
              dst_nodata=nodata, resampling=resampling)
    return dst


def read_category(path, grid):
    """用最近邻给目标格赋源类别代码，避免混合类别编号。"""
    with rio.open(path) as ds:
        raw, transform, crs = subset(ds, grid)
    return warp(raw.filled(0), transform, crs, grid, Resampling.nearest, 0, "uint8")


def binary_classes(raw, family):
    """依据来源产品的编码表将不透水、其他有效地表和未知位置分别映射为 1、2、0。"""
    positive, known = SOURCE_CODES[family]
    return np.where(raw == positive, 1, np.where(np.isin(raw, tuple(known)), 2, 0)).astype("uint8")


def worldcover_fractions(path, grid):
    """分别计算各类对目标格的覆盖比例，未知部分只占面积，不为任何类别提供支持。"""
    with rio.open(path) as ds:
        raw, transform, crs = subset(ds, grid)
    raw = raw.filled(0)
    fractions = []
    for code in WORLDCOVER_CODES:
        indicator = (raw == code).astype("float32")
        values = warp(indicator, transform, crs, grid, Resampling.average, -1, "float32")
        fractions.append(np.maximum(values, 0))
    return np.stack(fractions)


def load_scene(folder: Path, grid, study, expected_date):
    """在原始分辨率上处理 QA 和无效波段值，再把有效反射率对齐到目标网格，返回影像、掩膜和来源信息。"""
    product = folder.name
    mtl = parse_mtl_metadata(folder / f"{product}_MTL.txt")
    if mtl["DATE_ACQUIRED"] != expected_date or mtl["LANDSAT_PRODUCT_ID"] != product:
        raise ValueError(f"影像日期或产品号与配置不一致：{product}")
    sensor = mtl["SPACECRAFT_ID"]
    bands = {"LANDSAT_5": (1, 2, 3, 4, 5, 7), "LANDSAT_8": (2, 3, 4, 5, 6, 7)}[sensor]

    def read(suffix):
        """以产品标识和文件后缀定位单个波段，读取覆盖研究区的子窗口。"""
        with rio.open(folder / f"{product}_{suffix}.TIF") as ds:
            return subset(ds, grid)

    qa, transform, crs = read("QA_PIXEL")
    sat, sat_transform, sat_crs = read("QA_RADSAT")
    if (sat.shape, sat_transform, sat_crs) != (qa.shape, transform, crs):
        raise ValueError(f"QA_RADSAT 未对齐：{product}")
    # 先在原生网格识别无效观测，防止重采样将受污染的值混入邻近像元。
    native_valid = mask_qa_pixel(qa.filled(1), sensor) & mask_qa_radsat(sat.filled(0), sensor)
    native_valid &= ~np.ma.getmaskarray(qa)
    valid = (warp(native_valid.astype("uint8"), transform, crs, grid, Resampling.nearest, 0) == 1) & study
    layers = []
    for band in bands:
        dn, b_transform, b_crs = read(f"SR_B{band}")
        if (dn.shape, b_transform, b_crs) != (qa.shape, transform, crs):
            raise ValueError(f"反射率波段未对齐：{product} B{band}")
        scale, offset = float(mtl[f"REFLECTANCE_MULT_BAND_{band}"]), float(mtl[f"REFLECTANCE_ADD_BAND_{band}"])
        scaled = np.where(native_valid & (dn.filled(0) != 0), dn.filled(0).astype("float32") * scale + offset, -9999)
        arr = warp(scaled, transform, crs, grid, Resampling.bilinear, -9999)
        layers.append(arr)
        valid &= (arr != -9999) & np.isfinite(arr)
    sr = np.stack(layers)
    sr[:, ~valid] = -9999
    return sr, valid, dict(product_id=product, acquired=expected_date,
                           scene_cloud=float(mtl["CLOUD_COVER"]), source_crs=str(crs))
