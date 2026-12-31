"""将静态地形和河网对齐到影像网格，分别记录地理数据年代与影像观测日期。"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path

import geopandas as gpd
import numpy as np
import rasterio
import shapely
from rasterio.windows import Window

from rs_urban.config import load_context
from rs_urban.optimized_classification.contracts import FEATURE_NAMES, FEATURE_SCHEMA_ID
from rs_urban.preprocess import _compute_terrain_arrays

STATIC_NAMES = FEATURE_NAMES[18:]
NODATA = -9999.0


def river_distance_grid(rivers, transform, height, width, block_rows=128):
    """以像元中心为起点，分行计算到投影河流线的最近距离，结果以米计。"""
    if rivers.crs is None or rivers.crs.to_epsg() != 32648:
        raise ValueError("River distances require EPSG:32648, in metres")
    if rivers.empty or rivers.geometry.is_empty.any() or not rivers.is_valid.all():
        raise ValueError("A nonempty, valid river line network is required")
    if not rivers.geom_type.isin(['LineString', 'MultiLineString']).all():
        raise ValueError("River source must contain line geometries")
    tree = shapely.STRtree(rivers.geometry.to_numpy())
    result = np.empty((height, width), dtype=np.float32)
    for start in range(0, height, block_rows):
        stop = min(height, start + block_rows)
        rows, cols = np.indices((stop - start, width))
        # 整数行列对应像元角点。各加半格后，以像元中心到河流线的最短距离作为特征。
        x = transform.c + (cols + 0.5) * transform.a + (rows + start + 0.5) * transform.b
        y = transform.f + (cols + 0.5) * transform.d + (rows + start + 0.5) * transform.e
        indices, distances = tree.query_nearest(shapely.points(x.ravel(), y.ravel()),
                                                 return_distance=True, all_matches=False)
        values = np.empty((stop - start) * width, dtype=np.float32)
        values[indices[0]] = distances
        result[start:stop] = values.reshape(stop - start, width)
    return result


def compute_static_covariates(dem_path, rivers, transform, crs, height, width, *,
                              smooth_window=5, buffer_cells=67):
    """按高程、坡角、湿度指数和河距的顺序返回四层辅助信息，湿度指数采用局部缓冲区汇流量。"""
    elevation, slope, twi, dem_valid = _compute_terrain_arrays(
        Path(dem_path), transform, crs, height, width, NODATA,
        smooth_window, buffer_cells,
    )
    distance = river_distance_grid(rivers, transform, height, width)
    values = np.stack([elevation, slope, twi, distance]).astype(np.float32)
    valid = dem_valid & np.all(np.isfinite(values) & (values != NODATA), axis=0)
    values[:, ~valid] = NODATA
    return values


def _sha256(path):
    """对源文件内容计算摘要，用于识别不同来源批次。"""
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def append_static_features(directory: Path, static_path: Path, source_provenance: dict) -> Path:
    """把静态四层接在影像十八层之后，同步剔除任一输入缺测的位置并写入来源说明。"""
    directory, static_path = Path(directory), Path(static_path)
    partial_path = directory/'spectral_texture18.tif'
    mask_path = directory/'valid_spectral_texture18.tif'
    partial_metadata = json.loads((directory/'spectral_texture18.json').read_text(encoding='utf-8'))
    counts = {0: 0, 1: 0, 255: 0}
    with rasterio.open(partial_path) as partial, rasterio.open(mask_path) as mask, \
         rasterio.open(static_path) as static:
        if partial.count != 18 or partial.descriptions != FEATURE_NAMES[:18]:
            raise ValueError('The image-derived input must use the first 18 contract features')
        if static.count != 4:
            raise ValueError('The static input must have exactly four covariate bands')
        if (partial.crs, partial.transform, partial.shape) != (static.crs, static.transform, static.shape):
            raise ValueError('Static covariates must exactly match the image grid')
        if (partial.crs, partial.transform, partial.shape) != (mask.crs, mask.transform, mask.shape):
            raise ValueError('Partial validity mask does not match its feature grid')
        profile = partial.profile.copy()
        profile.update(count=22, dtype='float32', nodata=NODATA, tiled=True,
                       blockxsize=256, blockysize=256, compress='deflate', predictor=3,
                       interleave='band')
        mask_profile = dict(profile, count=1, dtype='uint8', nodata=255, predictor=1)
        with rasterio.open(directory/'features.tif', 'w', **profile) as output, \
             rasterio.open(directory/'valid_features.tif', 'w', **mask_profile) as output_mask:
            output.descriptions = FEATURE_NAMES
            for start in range(0, partial.height, 128):
                window = Window(0, start, partial.width, min(128, partial.height-start))
                values = np.concatenate([partial.read(window=window), static.read(window=window)])
                incoming = mask.read(1, window=window)
                # 新增波段中任一变量缺测都会缩小可分类范围，原先的区外编码保持不变。
                valid = (incoming == 1) & np.all(np.isfinite(values) & (values != NODATA), axis=0)
                outgoing = np.where(incoming == 255, 255, valid.astype('uint8')).astype('uint8')
                values[:, ~valid] = NODATA
                output.write(values, window=window)
                output_mask.write(outgoing, 1, window=window)
                for code in counts:
                    counts[code] += int(np.sum(outgoing == code))
        grid = {'crs':str(partial.crs), 'bounds':list(partial.bounds),
                'resolution':list(partial.res), 'width':partial.width, 'height':partial.height,
                'transform':list(partial.transform.to_gdal())}
    metadata = {
        'feature_schema_id':FEATURE_SCHEMA_ID, 'feature_names':list(FEATURE_NAMES),
        'technical_handoff_complete':True, 'period_specific_source_verified':False,
        'source_epoch_policy':'Shared static reference covariates; not a historical observation for each image year',
        'radiometry':partial_metadata.get('radiometry'), 'grid':grid, 'mask_counts':counts,
        'partial_feature_sha256':_sha256(partial_path), 'static_covariate_sha256':_sha256(static_path),
        'sources':source_provenance,
        'limitations':[
            'Copernicus is a DSM with vegetation/building heights; no bare-earth removal was performed.',
            'HydroRIVERS is a regional modelled river network, not a period-specific survey or complete canal map.',
            'TWI uses the registered local buffer, not a full upstream catchment boundary.',
            '15m resampling does not create 15m independent elevation observations.',
            'Any fusion provenance limitations in the partial features still apply.',
        ],
    }
    path = directory/'features.json'
    path.write_text(json.dumps(metadata,ensure_ascii=False,indent=2),encoding='utf-8')
    return path


def main(argv=None):
    """根据目标分辨率计算缓冲范围，生成辅助图层并组装完整分类特征。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config',type=Path,default=Path('configs/optimized_classification.toml'))
    parser.add_argument('--env-file',type=Path,default=Path('.env'))
    parser.add_argument('--resolution',type=int,choices=[15,30],required=True)
    args = parser.parse_args(argv)
    ctx = load_context(args.config,args.env_file)
    cfg = ctx.config['terrain_hydro']
    provenance = json.loads((ctx.root/cfg['provenance_path']).read_text(encoding='utf-8'))
    base = ctx.data/'processed/optimized_classification'
    year = 1992 if args.resolution == 30 else 2021
    with rasterio.open(base/str(year)/f'{args.resolution}m'/'spectral_texture18.tif') as reference:
        transform, crs, height, width = reference.transform, reference.crs, reference.height, reference.width
        profile = reference.profile.copy()
    dem_path = ctx.data/cfg['dem_path']
    rivers_path = ctx.data/cfg['rivers_path']
    rivers = gpd.read_file(rivers_path,layer=cfg['rivers_layer'])
    if rivers.crs != crs:
        rivers = rivers.to_crs(crs)
    buffer_cells = math.ceil(cfg['twi_buffer_m']/args.resolution)
    print(f'Computing static {args.resolution}m terrain, buffer={buffer_cells} cells',flush=True)
    covariates = compute_static_covariates(dem_path,rivers,transform,crs,height,width,
                                           smooth_window=cfg['dem_smooth_window_pixels'],
                                           buffer_cells=buffer_cells)
    maximum = float(covariates[3][covariates[3]!=NODATA].max())
    if maximum >= cfg['river_selection_buffer_m']:
        raise ValueError('River subset buffer is insufficient to certify the nearest-line search')
    path = base/'static'/f'terrain_hydro_{args.resolution}m.tif'
    path.parent.mkdir(parents=True,exist_ok=True)
    profile.update(count=4, dtype='float32', nodata=NODATA, tiled=True, blockxsize=256,
                   blockysize=256, compress='deflate', predictor=3, interleave='band')
    with rasterio.open(path,'w',**profile) as output:
        output.write(covariates)
        output.descriptions = STATIC_NAMES
    static_metadata = {
        'features':list(STATIC_NAMES),'resolution_m':args.resolution,'twi_buffer_cells':buffer_cells,
        'twi_buffer_m':buffer_cells*args.resolution,'dem_smooth_window_pixels':cfg['dem_smooth_window_pixels'],
        'dem_smooth_window_m':cfg['dem_smooth_window_pixels']*args.resolution,
        'twi_method':'Priority-Flood with epsilon=1e-4 m, D8; ln(accumulation_cells*resolution_m/max(tan(slope),0.001))',
        'distance_method':'Exact Euclidean pixel-center to projected HydroRIVERS polylines',
        'maximum_distance_m':maximum,'river_selection_buffer_m':cfg['river_selection_buffer_m'],
        'selected_river_reaches':len(rivers),'dem_mosaic_sha256':_sha256(dem_path),
        'projected_rivers_sha256':_sha256(rivers_path),'sources':provenance,
    }
    path.with_suffix('.json').write_text(json.dumps(static_metadata,ensure_ascii=False,indent=2),encoding='utf-8')
    for current_year in ([1992,2021] if args.resolution==30 else [2021]):
        metadata=append_static_features(base/str(current_year)/f'{args.resolution}m',path,static_metadata)
        print(metadata,flush=True)
    return 0


if __name__=='__main__':
    raise SystemExit(main())
