"""从六个反射率波段派生十八维影像特征。地形和水文变量在下一步加入。"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import time
from pathlib import Path

import numpy as np
import rasterio
from numba import njit, prange
from rasterio.windows import Window
from rasterio.warp import Resampling, reproject

from rs_urban.config import load_context
from rs_urban.optimized_classification.contracts import FEATURE_NAMES, FEATURE_SCHEMA_ID, GridKey

PARTIAL_FEATURE_NAMES = FEATURE_NAMES[:18]
OFFSETS = ((0, 1), (1, 1), (1, 0), (1, -1))
NODATA = -9999.0


@njit(cache=True, parallel=True)
def _local_nir(nir, valid, quantized):
    """遍历有效中心像元，分别统计四个方向的灰度对以及局部近红外反射率。"""
    height, width = nir.shape
    result = np.full((5, height, width), NODATA, dtype=np.float32)
    for row in prange(height):
        for col in range(width):
            if not valid[row, col]:
                continue
            top, bottom = max(0, row - 2), min(height, row + 3)
            left, right = max(0, col - 2), min(width, col + 3)
            count, mean, m2 = 0, 0.0, 0.0
            for r in range(top, bottom):
                for c in range(left, right):
                    if valid[r, c]:
                        value = np.float64(nir[r, c])
                        count += 1
                        delta = value - mean
                        mean += delta / count
                        m2 += delta * (value - mean)
            result[3, row, col] = mean
            result[4, row, col] = math.sqrt(max(0.0, m2 / count))

            counts = np.zeros(256, dtype=np.int32)
            occupied = np.empty(256, dtype=np.int32)
            # 先在每个方向单独归一化，再平均有灰度对的方向，避免边缘空方向拉低统计量。
            direction_count = 0
            contrast_sum, variance_sum, entropy_sum = 0.0, 0.0, 0.0
            for direction in range(4):
                dr, dc = OFFSETS[direction]
                pairs, slots = 0, 0
                contrast, marginal_sum, marginal_square = 0.0, 0.0, 0.0
                for r in range(top, bottom):
                    for c in range(left, right):
                        rr, cc = r + dr, c + dc
                        if rr < top or rr >= bottom or cc < left or cc >= right:
                            continue
                        if not valid[r, c] or not valid[rr, cc]:
                            continue
                        i, j = int(quantized[r, c]), int(quantized[rr, cc])
                        # 同一灰度对在正反方向各计一次，因此联合概率分母为两倍的有效像元对数。
                        for index in (i * 16 + j, j * 16 + i):
                            if counts[index] == 0:
                                occupied[slots] = index
                                slots += 1
                            counts[index] += 1
                        pairs += 1
                        contrast += (i - j) ** 2
                        marginal_sum += i + j
                        marginal_square += i * i + j * j
                if pairs:
                    marginal_mean = marginal_sum / (2.0 * pairs)
                    contrast_sum += contrast / pairs
                    variance_sum += max(0.0, marginal_square / (2.0 * pairs) - marginal_mean ** 2)
                    entropy = 0.0
                    for slot in range(slots):
                        index = occupied[slot]
                        probability = counts[index] / (2.0 * pairs)
                        entropy -= probability * math.log2(probability)
                        counts[index] = 0
                    entropy_sum += entropy
                    direction_count += 1
            if direction_count:
                result[0, row, col] = contrast_sum / direction_count
                result[1, row, col] = variance_sum / direction_count
                result[2, row, col] = entropy_sum / direction_count
    return result


def local_nir_features(nir: np.ndarray, valid: np.ndarray) -> np.ndarray:
    """返回对比度、灰度边缘方差、以 2 为底的熵、近红外均值和总体标准差。
    共生矩阵使用 16 级灰度，后两项保留反射率量纲。5×5 窗口只统计
    影像内的有效邻居，无有效灰度对时相应纹理值缺测。
    """
    nir = np.asarray(nir, dtype=np.float32)
    valid = np.asarray(valid, dtype=bool) & np.isfinite(nir) & (nir != NODATA)
    # 灰度编号从 0 开始。反射率上限 1 映射到最高一级 15，原始均值不受量化影响。
    quantized = np.minimum(np.clip(np.where(valid, nir, 0), 0, 1) * 16, 15).astype(np.uint8)
    return _local_nir(nir, valid, quantized)


def _spectral(sr: np.ndarray, valid: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """在六个原始波段后追加七项光谱指数，同时更新有效区域。"""
    blue, green, red, nir, swir1, swir2 = sr.astype(np.float64)

    def ratio(a, b):
        """分母太小的比值写为 NaN，让该位置退出共同有效区。"""
        with np.errstate(divide="ignore", invalid="ignore"):
            return np.where(np.abs(b) > 1e-6, a / b, np.nan)

    # IBI 对比建成区响应 tb 与植被、水体背景 tv。
    tb = ratio(2 * swir1, swir1 + nir)
    tv = ratio(nir, nir + red) + ratio(green, green + swir1)
    # 下列七行的顺序决定特征栅格第 7 至 13 波段的含义。
    indices = np.asarray([
        ratio(nir - red, nir + red),  # NDVI 植被指数
        ratio(1.5 * (nir - red), nir + red + 0.5),  # SAVI 土壤调节植被指数
        ratio(green - swir1, green + swir1),  # MNDWI 改进水体指数
        ratio(swir1 - nir, swir1 + nir),  # NDBI 建筑指数
        ratio(swir2 - nir, swir2 + nir),  # UI 城镇指数
        ratio((swir1 + red) - (nir + blue), (swir1 + red) + (nir + blue)),  # BSI 裸土指数
        ratio(tb - tv, tb + tv),  # IBI 组合建筑指数
    ], dtype=np.float32)
    features = np.concatenate([sr, indices])
    valid = valid & np.all(np.isfinite(features) & (features != NODATA), axis=0)
    return features, valid


def build_partial_features(
    source: Path, source_mask: Path, out_dir: Path, *, year: int,
    block_rows: int = 64, radiometry: str,
) -> Path:
    """分行写入光谱、指数及近红外统计量，返回记录波段顺序和计算条件的元数据路径。
    分块只控制一次读入的行数。窗口边缘还需读取相邻块中的两行，
    以保证同一像元的统计结果不受分块边界影响。
    """
    source, source_mask, out_dir = Path(source), Path(source_mask), Path(out_dir)
    if block_rows <= 0:
        raise ValueError("block_rows must be positive")
    started = time.perf_counter()
    out_dir.mkdir(parents=True, exist_ok=True)
    valid_count = 0
    with rasterio.open(source) as src, rasterio.open(source_mask) as mask:
        if src.count != 6 or src.descriptions != FEATURE_NAMES[:6]:
            raise ValueError("Source must contain named blue/green/red/nir/swir1/swir2 bands")
        if (src.crs, src.transform, src.shape) != (mask.crs, mask.transform, mask.shape):
            raise ValueError("Reflectance source and validity mask must use the same grid")
        profile = src.profile.copy()
        profile.update(count=18, dtype="float32", nodata=NODATA, tiled=True,
                       blockxsize=256, blockysize=256, compress="deflate", predictor=3,
                       interleave="band")
        mask_profile = dict(profile, count=1, dtype="uint8", nodata=255, predictor=1)
        with rasterio.open(out_dir / "spectral_texture18.tif", "w", **profile) as dst, \
             rasterio.open(out_dir / "valid_spectral_texture18.tif", "w", **mask_profile) as dst_mask:
            dst.descriptions = PARTIAL_FEATURE_NAMES
            for start in range(0, src.height, block_rows):
                stop = min(src.height, start + block_rows)
                read_start, read_stop = max(0, start - 2), min(src.height, stop + 2)
                window = Window(0, read_start, src.width, read_stop - read_start)
                sr = src.read(window=window)
                source_valid = mask.read(1, window=window)
                spectral, valid = _spectral(sr, source_valid == 1)
                texture = local_nir_features(sr[3], valid)
                features = np.concatenate([spectral, texture])
                complete = valid & np.all(np.isfinite(features) & (features != NODATA), axis=0)
                features[:, ~complete] = NODATA
                final_mask = np.where(source_valid == 255, 255, complete.astype(np.uint8)).astype(np.uint8)
                core = slice(start - read_start, stop - read_start)
                target_window = Window(0, start, src.width, stop - start)
                dst.write(features[:, core], window=target_window)
                dst_mask.write(final_mask[core], 1, window=target_window)
                valid_count += int(np.sum(final_mask[core] == 1))
        grid = {"schema_version": 1, "crs": str(src.crs), "bounds": list(src.bounds),
                "resolution": list(src.res), "width": src.width, "height": src.height,
                "transform": list(src.transform.to_gdal())}
    source_hashes = {}
    for path in [source, source_mask]:
        with path.open("rb") as stream:
            source_hashes[str(path.resolve())] = hashlib.file_digest(stream, "sha256").hexdigest()
    metadata = {
        "status": "partial_features", "schema_id": "xindu_f18_spectral_texture_v1",
        "target_schema_id": FEATURE_SCHEMA_ID, "year": year,
        "feature_names": list(PARTIAL_FEATURE_NAMES), "missing_features": list(FEATURE_NAMES[18:]),
        "source_hashes": source_hashes, "radiometry": radiometry, "grid": grid,
        "window_size_pixels": 5, "window_ground_width_m": 5 * grid["resolution"][0],
        "glcm": {"levels": 16, "quantization": "clip [0,1], floor(value*16), upper index 15",
                 "offsets_row_col": [list(x) for x in OFFSETS], "symmetric": True,
                 "normalization": "each direction separately; average per-direction statistics",
                 "variance": "gray-level marginal population variance", "entropy_log_base": 2,
                 "missing_pairs": "direction excluded; no usable direction -> NoData"},
        "nir_statistics": "valid pixels in clipped 5x5 window; population standard deviation",
        "spectral_formulas": {
            "ndvi": "(nir-red)/(nir+red)", "savi": "1.5*(nir-red)/(nir+red+0.5)",
            "mndwi": "(green-swir1)/(green+swir1)", "ndbi": "(swir1-nir)/(swir1+nir)",
            "ui": "(swir2-nir)/(swir2+nir)",
            "bsi": "((swir1+red)-(nir+blue))/((swir1+red)+(nir+blue))",
            "ibi": "(Tb-Tv)/(Tb+Tv); Tb=2*swir1/(swir1+nir); Tv=nir/(nir+red)+green/(green+swir1)",
            "denominator": "abs(denominator)<=1e-6 -> missing; all features share final mask"},
        "valid_pixels": valid_count, "block_rows": block_rows,
        "elapsed_seconds": round(time.perf_counter() - started, 3),
        "training_permitted": False,
        "notes": ["Missing terrain/hydrology has not been imputed.",
                  "15m delivery fusion provenance requires original L1/PAN and source processing audit."],
    }
    metadata_path = out_dir / "spectral_texture18.json"
    metadata_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
    return metadata_path


def prepare_fusion_mask(source: Path, source_mask_30m: Path, destination: Path) -> Path:
    """把粗网格的质量标记以最近邻映射到融合网格，并剔除融合影像缺测处。该掩膜不包含原始全色影像的独立质量验证。"""
    source, source_mask_30m, destination = Path(source), Path(source_mask_30m), Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with rasterio.open(source) as fusion, rasterio.open(source_mask_30m) as mask30:
        if fusion.res != (15.0, 15.0) or mask30.res != (30.0, 30.0):
            raise ValueError("Fusion quality preparation requires a 15m image and 30m quality source")
        target = np.full(fusion.shape, 255, dtype=np.uint8)
        reproject(source=rasterio.band(mask30, 1), destination=target,
                  src_transform=mask30.transform, src_crs=mask30.crs, src_nodata=255,
                  dst_transform=fusion.transform, dst_crs=fusion.crs, dst_nodata=255,
                  resampling=Resampling.nearest)
        profile = fusion.profile.copy()
        profile.update(count=1, dtype="uint8", nodata=255, compress="deflate")
        with rasterio.open(destination, "w", **profile) as output:
            for _, window in fusion.block_windows():
                values = fusion.read(window=window)
                finite = np.all(np.isfinite(values) & (values != fusion.nodata), axis=0)
                rows, cols = window.toslices()
                part = target[rows, cols]
                part[(part != 255) & ~finite] = 0
                output.write(part, 1, window=window)
    hashes = {}
    for path in [source, source_mask_30m]:
        with path.open("rb") as stream:
            hashes[str(path.resolve())] = hashlib.file_digest(stream, "sha256").hexdigest()
    destination.with_suffix(".json").write_text(json.dumps({
        "method": "nearest_30m_delivery_mask_and_fusion_nodata",
        "original_pan_qa_verified": False, "source_hashes": hashes,
        "valid_pixels": int(np.sum(target == 1)),
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    return destination


def main(argv=None) -> int:
    """解析输入网格和输出目录，调度影像特征及质量掩膜生成。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("configs/optimized_classification.toml"))
    parser.add_argument("--env-file", type=Path, default=Path(".env"))
    parser.add_argument("--year", type=int, required=True)
    parser.add_argument("--resolution", type=int, choices=[15, 30], required=True)
    parser.add_argument("--block-rows", type=int, default=64)
    args = parser.parse_args(argv)
    key = GridKey(args.year, args.resolution)
    ctx = load_context(args.config, args.env_file)
    out_dir = ctx.data / "processed/optimized_classification" / str(key.year) / f"{key.resolution_m}m"
    if key.resolution_m == 30:
        source = ctx.data / f"processed/{key.year}/sr_30m.tif"
        source_mask = ctx.data / f"processed/{key.year}/valid_sr_30m.tif"
        radiometry = "SR_delivery"
    else:
        source = ctx.outputs / "rasters/pan_2021_6band_15m.tif"
        source_mask = out_dir / "delivery_valid_15m.tif"
        prepare_fusion_mask(source, ctx.data / "processed/2021/valid_sr_30m.tif", source_mask)
        radiometry = "delivery_6band_fusion_provenance_unverified"
    result = build_partial_features(source, source_mask, out_dir, year=key.year,
                                    block_rows=args.block_rows, radiometry=radiometry)
    print(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
