"""Static terrain/hydrology covariates and complete 22-band feature handoff.

Source observation periods are recorded separately from image years. Technical
completeness does not certify historical terrain or river positions.
"""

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

STATIC_NAMES = FEATURE_NAMES[18:]  # 高程、坡度、TWI、河距的固定输入顺序。
NODATA = -9999.0  # 地形协变量栅格的浮点缺测值。


def river_distance_grid(rivers, transform, height, width, block_rows=128):
    """Exact planar distance from pixel centers to projected river polylines."""
    # rivers 是投影后的河网；transform 把（列，行）换算为地图坐标。
    # height/width 是栅格行列数，block_rows 控制一次送入空间索引的像元行数。
    if rivers.crs is None or rivers.crs.to_epsg() != 32648:
        raise ValueError("River distances require EPSG:32648, in metres")
    if rivers.empty or rivers.geometry.is_empty.any() or not rivers.is_valid.all():
        raise ValueError("A nonempty, valid river line network is required")
    if not rivers.geom_type.isin(['LineString', 'MultiLineString']).all():
        raise ValueError("River source must contain line geometries")
    # 对线几何建空间索引：求每个像元中心到最近河网线的平面距离，单位米。
    tree = shapely.STRtree(rivers.geometry.to_numpy())
    result = np.empty((height, width), dtype=np.float32)
    for start in range(0, height, block_rows):
        stop = min(height, start + block_rows)
        rows, cols = np.indices((stop - start, width))
        # +0.5 从像元角点移到中心；start 将块内行号换为整幅栅格行号。
        x = transform.c + (cols + 0.5) * transform.a + (rows + start + 0.5) * transform.b
        y = transform.f + (cols + 0.5) * transform.d + (rows + start + 0.5) * transform.e
        indices, distances = tree.query_nearest(shapely.points(x.ravel(), y.ravel()),
                                                 return_distance=True, all_matches=False)
        values = np.empty((stop - start) * width, dtype=np.float32)
        # indices[0] 是输入点编号，按它把最近距离放回原像元位置。
        values[indices[0]] = distances
        result[start:stop] = values.reshape(stop - start, width)
    return result


def compute_static_covariates(dem_path, rivers, transform, crs, height, width, *,
                              smooth_window=5, buffer_cells=67):
    """Return elevation(m), slope(deg), local buffered D8 TWI and river distance(m)."""
    # dem_path 指向地表高程栅格；crs 与 transform 定义目标网格。smooth_window 是平滑窗口像元边长；
    # buffer_cells 是汇流计算时向外延伸的像元数，避免在研究区边缘直接截断上游汇流。
    elevation, slope, twi, dem_valid = _compute_terrain_arrays(
        Path(dem_path), transform, crs, height, width, NODATA,
        smooth_window, buffer_cells,
    )
    distance = river_distance_grid(rivers, transform, height, width)
    # elevation（米）、slope（度）、twi（湿润指数）、distance（米）共同有效才写值。
    values = np.stack([elevation, slope, twi, distance]).astype(np.float32)
    valid = dem_valid & np.all(np.isfinite(values) & (values != NODATA), axis=0)
    values[:, ~valid] = NODATA
    return values


def _sha256(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def append_static_features(directory: Path, static_path: Path, source_provenance: dict) -> Path:
    """Append four aligned static bands, propagating missingness across all 22."""
    # directory 内已有 18 维影像特征；static_path 是同网格四项地形水文栅格。
    # source_provenance 登记两个数据源的出处、时期与派生方法；返回 features.json 路径。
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
                # incoming 是原影像掩膜，outgoing 是同时纳入静态变量后的有效性标记。
                incoming = mask.read(1, window=window)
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
