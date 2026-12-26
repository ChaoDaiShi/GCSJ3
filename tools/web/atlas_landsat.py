"""制作图志的 30 m 反射率对照图，仅从公开 Landsat C2 L2 读取报告窗口。

--fetch 在网络可用时运行一次。保留窗口科学数据与不含访问签名的来源记录。
同一网格不代表同一统计掩膜。本工具没有读取 2021 区界，不计算区内分类面积。
"""
from __future__ import annotations

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import rasterio
from matplotlib.colors import LinearSegmentedColormap
from rasterio.transform import from_bounds
from rasterio.warp import reproject, Resampling
from rasterio.windows import Window

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from rs_urban.config import add_common_args, load_context
from rs_urban.preprocess import mask_and_scale_surface_reflectance

PC = "https://planetarycomputer.microsoft.com/api"
COLLECTION = f"{PC}/stac/v1/collections/landsat-c2-l2/items"
BANDS = ("blue", "green", "red", "nir08", "swir16", "swir22", "qa_pixel", "qa_radsat")
MODES = {
    # 跨期固定显示范围，避免逐景直方图拉伸把真实差异抹平。
    "visible": dict(order=[2, 1, 0], low=[.034, .052, .034], high=[.206, .194, .170], exponent=.82),
    "infrared": dict(order=[5, 3, 2], low=[.050, .065, .037], high=[.265, .473, .190], exponent=.83),
}
VEGETATION = ["#413650", "#925d4d", "#daa477", "#f4e4bd", "#afc9a1", "#569477", "#185944", "#07322d"]
MISSING = [38, 43, 52]


def source(ctx, year):
    return json.loads((ctx.reports / f"data/preprocess_{year}.json").read_text(encoding="utf-8"))


def fetch(ctx, year):
    import requests

    scene = source(ctx, year)
    product = scene["product_id"]
    folder = ctx.data / "interim/atlas" / product
    folder.mkdir(parents=True, exist_ok=True)
    parts = product.split("_")
    item = "_".join(parts[:4] + parts[5:])
    url = f"{COLLECTION}/{item}"
    info = requests.get(url, timeout=30)
    info.raise_for_status()
    stac = info.json()
    assets = stac["assets"]
    if stac["properties"]["datetime"][:10] != scene["acquisition_date"]:
        raise ValueError("采集日期与项目记录不符")
    for key in (*BANDS, "mtl.txt"):
        if assets[key]["href"].split("/")[-2] != product:
            raise ValueError(f"产品号与项目报告不一致：{key}")
    access = requests.get(f"{PC}/sas/v1/token/landsateuwest/landsat-c2", timeout=30)
    access.raise_for_status()
    token = access.json()["token"]
    metadata = requests.get(assets["mtl.txt"]["href"] + "?" + token, timeout=30)
    if not metadata.ok or product not in metadata.text:
        raise ValueError("产品元数据不能验证")
    (folder / (product + "_MTL.txt")).write_bytes(metadata.content)
    target = from_bounds(*scene["bounds"], scene["width"], scene["height"])

    def read_band(key):
        out = folder / f"{key}.tif"
        if out.exists():
            with rasterio.open(out) as cached:
                if cached.tags().get("product") != product or cached.tags().get("band") != key:
                    raise ValueError(f"请核对已保存的波段 {out.name}")
                cached.read(1)
            return
        # 使用公开 COG 的 Range 读取；只读取目标矩形及重采样需要的边缘。
        with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_TIMEOUT="35",
                          GDAL_HTTP_MULTIRANGE="SERIAL", CPL_VSIL_CURL_USE_HEAD="NO"):
            try:
                with rasterio.open(assets[key]["href"] + "?" + token) as ds:
                    if str(ds.crs) != scene["crs"] or ds.res != (30, 30):
                        raise ValueError(f"{key} 与报告投影或分辨率不符")
                    w = ds.window(*scene["bounds"])
                    w = Window(int(w.col_off)-2, int(w.row_off)-2, scene["width"]+5, scene["height"]+5)
                    values = ds.read(1, window=w)
                    transform = ds.window_transform(w)
            except rasterio.errors.RasterioError as error:
                raise RuntimeError(f"读取公开数据窗口失败 {product}/{key} ({type(error).__name__})") from None
        with rasterio.open(out, "w", driver="GTiff", width=values.shape[1], height=values.shape[0],
                           count=1, dtype=values.dtype, crs=scene["crs"], transform=transform,
                           compress="deflate", predictor=2) as ds:
            ds.write(values, 1)
            ds.update_tags(product=product, band=key)
        print(year, key, values.shape, int(values.min()), int(values.max()), flush=True)

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(read_band, BANDS))
    public_info = {"item": url, "id": product, "date": scene["acquisition_date"],
                   "target_transform": list(target)[:6], "assets": {k: assets[k]["href"].split("?")[0]
                   for k in (*BANDS, "mtl.txt")}}
    (folder / "sources.json").write_text(json.dumps(public_info, indent=2), encoding="utf-8")


def reflectance(ctx, year):
    info = source(ctx, year)
    folder = ctx.data / "interim/atlas" / info["product_id"]
    provenance = json.loads((folder / "sources.json").read_text(encoding="utf-8"))
    if provenance["id"] != info["product_id"] or provenance["date"] != info["acquisition_date"]:
        raise ValueError("元数据与报告不符")
    data = []
    meta = None
    for key in BANDS:
        with rasterio.open(folder / f"{key}.tif") as ds:
            spatial = (ds.transform, ds.crs, ds.shape)
            if meta is not None and meta != spatial:
                raise ValueError("同景波段未配准")
            meta = spatial
            data.append(ds.read(1))
    src_transform, crs, _ = meta
    sr, band_masks = mask_and_scale_surface_reflectance(
        np.stack(data[:6]), data[6], info["sensor"], qa_radsat=data[7],
    )
    mask = band_masks.all(axis=0).astype("uint8")
    sr[:, mask == 0] = -9999
    target = from_bounds(*info["bounds"], info["width"], info["height"])
    onto = dict(src_crs=crs, src_transform=src_transform, dst_crs=info["crs"], dst_transform=target)
    target_mask = np.zeros((info["height"], info["width"]), dtype="uint8")
    reproject(mask, target_mask, resampling=Resampling.nearest, **onto)
    result = np.full((6, *target_mask.shape), -9999, dtype="float32")
    reproject(sr, result, src_nodata=-9999, dst_nodata=-9999, resampling=Resampling.bilinear, **onto)
    good = (target_mask == 1) & np.all(result != -9999, axis=0)
    result[:, ~good] = np.nan
    return result


def rgb(sr, mode):
    """由无量纲地表反射率绘制同尺度的 RGB、小波段合成或 NDVI 专题图。"""
    valid = np.isfinite(sr[0])
    if mode == "ndvi":
        den = sr[3] + sr[2]
        valid &= den > 0
        idx = np.divide(sr[3] - sr[2], den, where=valid, out=np.zeros_like(den))
        cmap = LinearSegmentedColormap.from_list("canopy", VEGETATION, N=512)
        pixels = cmap((idx + .2) / 1.0, bytes=True)[..., :3].copy()
    else:
        spec = MODES[mode]
        low, high = (np.array(spec[k], dtype=np.float32) for k in ("low", "high"))
        channels = sr[spec["order"]].transpose(1, 2, 0)
        scaled = np.clip((np.nan_to_num(channels) - low) / (high - low), 0, 1)
        pixels = np.rint(255 * scaled**spec["exponent"]).astype("uint8")
    pixels[~valid] = MISSING
    return pixels


def render_windows(ctx, out, private=None):
    """绘图和取样共用同一地理网格。科学值独立存储，绝不从有损缩略图反推。"""
    left, right = (source(ctx, year) for year in ctx.config["years"])
    fields = ("bounds", "crs", "width", "height", "bands")
    if any(left[k] != right[k] for k in fields):
        raise ValueError("两景的报告网格或波段不相同")
    dst = out / "figures"
    dst.mkdir(exist_ok=True, parents=True)
    h, w = left["height"], left["width"]
    index = dict(display=MODES, ndvi={"domain": [-.2, .8], "colors": VEGETATION},
                 nodata=MISSING, grid={k: left[k] for k in fields}, records=[])
    spectra = np.lib.format.open_memmap(private or out / "spectra.npy", mode="w+", dtype="<f4", shape=(h, w, 2, 6))
    for i, survey in enumerate([left, right]):
        year = survey["year"]
        sr = reflectance(ctx, year)
        spectra[:, :, i, :] = sr.transpose(1, 2, 0)
        source_info = json.loads((ctx.data / "interim/atlas" / survey["product_id"] /
                                  "sources.json").read_text(encoding="utf-8"))
        index["records"].append(dict(year=year, item=source_info["item"], id=source_info["id"],
                                    valid_pixels=int(np.isfinite(sr[0]).sum())))
        for mode in [*MODES, "ndvi"]:
            pixels = rgb(sr, mode)
            with rasterio.open(dst / f"{mode}-{year}.webp", "w", driver="WEBP", quality=94, count=3,
                               width=w, height=h, dtype="uint8", crs=survey["crs"],
                               transform=from_bounds(*survey["bounds"], w, h)) as ds:
                ds.write(pixels.transpose(2, 0, 1))
    spectra.flush()
    (dst / "landsat.json").write_text(json.dumps(index, indent=2), encoding="utf-8")
    return index


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    add_common_args(parser)
    parser.add_argument("--fetch", action="store_true", help="按报告读取 USGS 两期科学产品的公共矩形窗口")
    parser.add_argument("--render", type=Path, help="绘制两期遥感对照图，另存未拉伸的取样数据")
    args = parser.parse_args()
    context = load_context(args.config, args.env_file)
    for date in context.config["years"]:
        if args.fetch:
            fetch(context, date)
        if not args.render:
            sr = reflectance(context, date)
            print(date, sr.shape, np.isfinite(sr[0]).mean(), np.nanpercentile(sr, (1, 25, 50, 75, 98), axis=(1,2)), flush=True)
    if args.render:
        print(render_windows(context, args.render)["records"])
