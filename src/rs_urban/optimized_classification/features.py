"""Compute the 18 image-derived features; terrain/hydrology remain missing.

The partial filenames deliberately differ from the complete 22-band handoff.
GLCMs follow the project's frozen four-direction, masked 5x5 contract.
"""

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

PARTIAL_FEATURE_NAMES = FEATURE_NAMES[:18]  # 六反射波段、七指数、三纹理、两局部统计。
OFFSETS = ((0, 1), (1, 1), (1, 0), (1, -1))  # 灰度邻接对的四个（行、列）步长。
NODATA = -9999.0  # 写入浮点栅格的缺测标记；反射率 0 可是有效观测。


@njit(cache=True, parallel=True)
def _local_nir(nir, valid, quantized):
    # nir 是原始近红外反射率，valid 是有效像元布尔掩膜，quantized 是对应的 0～15 灰度。
    # result 形状为 (5, 行, 列)，分别存对比度、方差、熵、近红外均值、近红外总体标准差。
    height, width = nir.shape
    result = np.full((5, height, width), NODATA, dtype=np.float32)
    for row in prange(height):
        for col in range(width):
            if not valid[row, col]:
                continue
            top, bottom = max(0, row - 2), min(height, row + 3)
            left, right = max(0, col - 2), min(width, col + 3)
            # 以当前像元为中心裁出 5×5 窗口。count 计入有效像元，m2 累加相对均值的平方偏差。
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

            # 16×16 共生矩阵压成 256 格。occupied 只记录出现过的灰度对，便于逐方向清空。
            counts = np.zeros(256, dtype=np.int32)
            occupied = np.empty(256, dtype=np.int32)
            direction_count = 0
            contrast_sum, variance_sum, entropy_sum = 0.0, 0.0, 0.0
            for direction in range(4):
                dr, dc = OFFSETS[direction]
                # pairs 数实际相邻像元对；slots 数矩阵中已占用的格子。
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
                        # 同时登记 (i,j) 和 (j,i)，得到对称 GLCM，概率分母为 2×pairs。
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
                    # 边缘分布方差 = E[灰度²] - E[灰度]²；熵为 -Σ p log₂(p)。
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
            # 只平均至少含一对有效邻接像元的方向。没有可用方向时保留缺测标记。
            if direction_count:
                result[0, row, col] = contrast_sum / direction_count
                result[1, row, col] = variance_sum / direction_count
                result[2, row, col] = entropy_sum / direction_count
    return result


def local_nir_features(nir: np.ndarray, valid: np.ndarray) -> np.ndarray:
    """Return contrast, marginal variance, log2 entropy, mean and population std.

    Image edges use clipped windows. Invalid neighbours are excluded; a window
    without valid pairs has missing GLCM values. Only quantization clips [0,1].
    """
    # 只有量化用的分支裁剪至 [0,1]，用于均值和标准差的反射率保留原值。
    nir = np.asarray(nir, dtype=np.float32)
    valid = np.asarray(valid, dtype=bool) & np.isfinite(nir) & (nir != NODATA)
    quantized = np.minimum(np.clip(np.where(valid, nir, 0), 0, 1) * 16, 15).astype(np.uint8)
    return _local_nir(nir, valid, quantized)


def _spectral(sr: np.ndarray, valid: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    # sr 的轴顺序是 (波段, 行, 列)，valid 是预处理阶段给出的二维有效范围。
    blue, green, red, nir, swir1, swir2 = sr.astype(np.float64)

    def ratio(a, b):
        # a、b 是逐像元分子、分母。接近零的分母标记为 NaN，由统一掩膜排除。
        with np.errstate(divide="ignore", invalid="ignore"):
            return np.where(np.abs(b) > 1e-6, a / b, np.nan)

    tb = ratio(2 * swir1, swir1 + nir)  # IBI 分子和分母共用的建设响应。
    tv = ratio(nir, nir + red) + ratio(green, green + swir1)  # IBI 的植被和水体背景响应。
    indices = np.asarray([
        ratio(nir - red, nir + red),  # NDVI：植被指数。
        ratio(1.5 * (nir - red), nir + red + 0.5),  # SAVI：取土壤调节常数 L=0.5。
        ratio(green - swir1, green + swir1),  # MNDWI：水体指数。
        ratio(swir1 - nir, swir1 + nir),  # NDBI：建筑指数。
        ratio(swir2 - nir, swir2 + nir),  # UI：城市指数。
        ratio((swir1 + red) - (nir + blue), (swir1 + red) + (nir + blue)),  # BSI：裸土指数。
        ratio(tb - tv, tb + tv),  # IBI：建设用地组合指数。
    ], dtype=np.float32)
    features = np.concatenate([sr, indices])
    valid = valid & np.all(np.isfinite(features) & (features != NODATA), axis=0)
    return features, valid


def build_partial_features(
    source: Path, source_mask: Path, out_dir: Path, *, year: int,
    block_rows: int = 64, radiometry: str,
) -> Path:
    """Write a masked 18-band partial handoff, preserving the source grid.

    The two-row input halo makes results independent of block boundaries.
    This operation reads no labels and does not write a complete 22-band file.
    """
    # source/source_mask 分别是六波段反射率和同网格质量掩膜；out_dir 存特征、掩膜和说明 JSON。
    # block_rows 控制一次写入的核心行数；year、radiometry 记录影像年及反射率来源口径。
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
        # profile 以输入的投影、仿射变换和长宽为准，改为 18 波段浮点 GeoTIFF，掩膜单独写。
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
                # 5×5 窗口需要上下各两行；读入邻块边缘，最后只写当前块的核心。
                read_start, read_stop = max(0, start - 2), min(src.height, stop + 2)
                window = Window(0, read_start, src.width, read_stop - read_start)
                sr = src.read(window=window)
                source_valid = mask.read(1, window=window)
                spectral, valid = _spectral(sr, source_valid == 1)
                texture = local_nir_features(sr[3], valid)
                features = np.concatenate([spectral, texture])
                complete = valid & np.all(np.isfinite(features) & (features != NODATA), axis=0)
                features[:, ~complete] = NODATA
                # 原区外值维持 255；区内 18 项全部有效才置 1，否则为 0。
                final_mask = np.where(source_valid == 255, 255, complete.astype(np.uint8)).astype(np.uint8)
                core = slice(start - read_start, stop - read_start)
                target_window = Window(0, start, src.width, stop - start)
                dst.write(features[:, core], window=target_window)
                dst_mask.write(final_mask[core], 1, window=target_window)
                valid_count += int(np.sum(final_mask[core] == 1))
        # crs 表示投影；bounds 为左、下、右、上坐标；resolution 为横纵像元大小。
        # width/height 分别是列数/行数，transform 是 GDAL 顺序的六个仿射参数。
        grid = {"schema_version": 1, "crs": str(src.crs), "bounds": list(src.bounds),
                "resolution": list(src.res), "width": src.width, "height": src.height,
                "transform": list(src.transform.to_gdal())}
    source_hashes = {}
    for path in [source, source_mask]:
        with path.open("rb") as stream:
            source_hashes[str(path.resolve())] = hashlib.file_digest(stream, "sha256").hexdigest()
    # 元数据声明 18 维阶段产物、目标 22 维契约、缺少的变量及输入哈希。training_permitted=False
    # 说明这份 18 维文件是上游交接产物；另行定义的 18 维消融由固定空间折的实验工具执行。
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
    """Map the delivered 30m quality mask to the fusion grid with nearest.

    Fusion NoData further excludes pixels; this does not verify original PAN QA.
    """
    # source 是 15 m 融合影像；source_mask_30m 是 30 m SR 观测掩膜；destination 存派生的 15 m 掩膜。
    source, source_mask_30m, destination = Path(source), Path(source_mask_30m), Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with rasterio.open(source) as fusion, rasterio.open(source_mask_30m) as mask30:
        if fusion.res != (15.0, 15.0) or mask30.res != (30.0, 30.0):
            raise ValueError("Fusion quality preparation requires a 15m image and 30m quality source")
        target = np.full(fusion.shape, 255, dtype=np.uint8)
        # 掩膜是离散编码，因此重采样用最近邻；15 m 影像自身的无效值再与掩膜做交集。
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
