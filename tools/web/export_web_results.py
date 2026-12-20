"""Export the verified local Xindu comparison batch for Vite's public directory."""

import argparse
import csv
import hashlib
import json
import mimetypes
from pathlib import Path
import shutil
import tomllib

import geopandas as gpd
import numpy as np
from PIL import Image
import rasterio
from rasterio.transform import array_bounds
from rasterio.warp import Resampling, calculate_default_transform, reproject, transform_bounds

from web_analysis import compute_topics, grid_weights
from rs_urban.web_analysis import association_stats, METRICS, ASSOCIATION_FACTORS
from publish_impervious import export_experiment
from classifier_comparison import export_accuracy
from rs_urban.optimized_classification.evaluation import compute_kappa

ROOT = Path(__file__).resolve().parents[2]
YEARS = (1992, 2021)
GRIDS = ((1992, 30), (2021, 30), (2021, 15))
RUN_ID = 'xindu-manual-20261123'


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def read_expansion(directory):
    def rows(name):
        with (directory / f'{name}_change_1992_2021.csv').open(encoding='utf-8-sig', newline='') as stream:
            return [{key: value if key in ('unit_id', 'name', 'unit_type') else float(value)
                     for key, value in row.items()} for row in csv.DictReader(stream)]

    return {'elapsed_years': YEARS[1] - YEARS[0], 'district': rows('district')[0], 'townships': rows('township')}


def export_layers(public_api, batch_dir, candidate, boundary, classes, change_classes, legend_config):
    # public_api 是本地静态 API 根目录，batch_dir 是批次相对目录，candidate 指向最终分类和变化图。
    # boundary 提供行政区矢量，classes/change_classes 是按类别码索引的颜色表，legend_config 是图例。
    layers = []
    for layer_id, source_layer, title in [
        ('study_area', 'study_area', '研究区边界'), ('townships', 'townships', '九街镇边界'),
        ('waterways', 'rivers', 'HydroRIVERS 河网'),
    ]:
        source = boundary if layer_id != 'waterways' else ROOT / 'data/processed/ancillary/hydrorivers_v10_xindu_30km.gpkg'
        frame = gpd.read_file(source, layer=source_layer).to_crs(4326)
        relative = f'{batch_dir}/layers/{layer_id}.geojson'
        path = public_api / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(frame.to_json(ensure_ascii=False, drop_id=False, to_wgs84=True), encoding='utf-8')
        layers.append({
            # GeoJSON 按经纬度传输，bounds_lonlat 依次为西、南、东、北。
            'layer_id': layer_id, 'title': title, 'kind': 'geojson', 'year': None if layer_id == 'waterways' else 2021,
            'resolution_m': None, 'legend_id': None, 'bounds_lonlat': frame.total_bounds.tolist(),
            'image_bounds_3857': None, 'ref': ready(relative),
        })
    rasters = [(f'lulc_{year}_30m', f'{year} 年分类', year,
                candidate / f'lulc_{year}_final_30m.tif', 'class', classes) for year in YEARS]
    rasters.append(('urban_change_30m', '1992—2021 年建设用地变化', None,
                    candidate / 'change_1992_2021_30m.tif', 'change', change_classes))
    return {**legend_config, 'layers': layers + project_layers(public_api, batch_dir, rasters)}


def project_layers(public_api, batch_dir, rasters):
    layers = []
    for layer_id, title, year, path, legend_id, palette in rasters:
        # 仅将显示用图像变换到 Web Mercator，最近邻重采样保留整数类别。统计依据原始投影栅格。
        with rasterio.open(path) as ds:
            transform, width, height = calculate_default_transform(ds.crs, 'EPSG:3857', ds.width, ds.height, *ds.bounds)
            labels = np.zeros((height, width), dtype=np.uint8)
            reproject(rasterio.band(ds, 1), labels, dst_transform=transform, dst_crs='EPSG:3857',
                      src_nodata=0, dst_nodata=0, resampling=Resampling.nearest)
        bounds = array_bounds(height, width, transform)
        relative = f'{batch_dir}/files/{layer_id}.png'
        layer_path = public_api / relative
        layer_path.parent.mkdir(parents=True, exist_ok=True)
        Image.fromarray(palette[labels]).save(layer_path)
        layers.append({
            # image_bounds_3857 供影像叠加定位，legend_id 选择地类或变化的图例。
            'layer_id': layer_id, 'title': title, 'kind': 'image', 'year': year,
            'resolution_m': 30, 'legend_id': legend_id, 'image_bounds_3857': bounds,
            'bounds_lonlat': transform_bounds('EPSG:3857', 'EPSG:4326', *bounds), 'ref': ready(relative),
        })
    return layers


def ready(relative):
    # path 以静态 API 根目录为基准。reason 为缺失或未就绪原因，可用资源填写空值。
    return {'status': 'ready', 'path': relative, 'reason': None}


def export_artifacts(public_api, batch_dir, files):
    result = []
    for title, filename, source, kind in files:
        relative = f'{batch_dir}/files/{filename}'
        destination = public_api / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        # 分模型的 GeoTIFF 和转移表由 export_accuracy 直接生成在成果目录中。
        if source != destination:
            shutil.copyfile(source, destination)
        result.append({
            'artifact_id': destination.stem, 'title': title, 'kind': kind, 'filename': filename,
            'path': relative, 'media_type': mimetypes.guess_type(filename)[0] or 'application/octet-stream',
            'size_bytes': destination.stat().st_size,
        })
    return {'files': result}


def expansion_by_model(rows, totals):
    """年均强度以辖区总面积为分母。两期建设面积仅统计共同有效区。"""
    years = YEARS[1] - YEARS[0]
    records = []
    for row in rows:
        uid = row['unit_id']
        total = totals[uid]
        matrix = np.asarray(row['matrix_km2'])
        annual = row['net_km2'] / years
        records.append({
            'unit_id': uid, 'name': row['name'],
            'unit_type': 'district' if uid == '510114' else ('town' if row['name'].endswith('镇') else 'street'),
            'total_area_km2': total, 'comparable_area_km2': row['comparable_area_km2'],
            'valid_ratio': row['comparable_area_km2'] / total,
            'built_1992_km2': float(matrix[0, :].sum()), 'built_2021_km2': float(matrix[:, 0].sum()),
            'persistent_km2': float(matrix[0, 0]), 'added_km2': row['added_km2'],
            'lost_km2': row['lost_km2'], 'net_km2': row['net_km2'],
            'annual_net_km2': annual, 'annual_intensity_pct': annual / total * 100,
        })
    return {'elapsed_years': years, 'district': records[0], 'townships': records[1:]}


def export_model_files(public_api, batch_dir, model, first, last, profile, palette, change_palette, expansion, topics):
    """输出同一模型的两期地类、建设变化、地图预览、街镇表和专题数据。"""
    folder = f'{batch_dir}/models/{model}'
    (public_api / folder / 'files').mkdir(parents=True, exist_ok=True)
    valid = np.isin(first, (1, 2, 3, 4)) & np.isin(last, (1, 2, 3, 4))
    change = np.select([~valid, (first == 1) & (last == 1), last == 1, first == 1],
                       [0, 1, 2, 3], default=4).astype('uint8')
    downloads = {str(year): f'{batch_dir}/files/{model}-{year}-30m.tif' for year in YEARS}
    downloads.update(change=f'{folder}/{model}-change-30m.tif', expansion=f'{folder}/{model}-expansion.csv',
                     topics=f'{folder}/{model}-topics.json', transitions=f'{batch_dir}/files/{model}-transitions-30m.csv')
    with rasterio.open(public_api / downloads['change'], 'w',
                       **dict(profile, dtype='uint8', count=1, nodata=0, compress='deflate')) as dst:
        dst.write(change, 1)
    with (public_api / downloads['expansion']).open('w', newline='', encoding='utf-8-sig') as file:
        writer = csv.DictWriter(file, fieldnames=list(expansion['district']))
        writer.writeheader()
        writer.writerows([expansion['district'], *expansion['townships']])
    (public_api / downloads['topics']).write_text(json.dumps(
        {'model_id': model, 'resolution_m': 30, 'expansion': expansion, **topics},
        ensure_ascii=False, allow_nan=False), encoding='utf-8')
    layers = [(f'lulc_{year}_30m', f'{year} 年分类', year, public_api / downloads[str(year)], 'class', palette)
              for year in YEARS]
    layers.append(('urban_change_30m', '1992—2021 年建设用地变化', None,
                   public_api / downloads['change'], 'change', change_palette))
    return project_layers(public_api, folder, layers), downloads


def export(public_api, impervious_run=None, standalone_run=None):
    reports = ROOT / 'reports/optimized_classification' / RUN_ID
    outputs = ROOT / 'outputs/optimized_classification' / RUN_ID
    config = tomllib.loads((ROOT / 'configs/project.toml').read_text(encoding='utf-8'))
    classes = [{'code': row['code'], 'name': row['name'], 'color': row['color']} for row in config['classes']]
    legend = [{'name': row['name'], 'color': row['color']} for row in classes]
    palette = np.array([[0, 0, 0, 0], *[
        [*bytes.fromhex(row['color'][1:]), 255] for row in classes
    ]], dtype=np.uint8)
    batch_dir = f'runs/{RUN_ID}'
    folders = (ROOT / 'outputs/rasters', outputs / 'change_analysis/rasters')
    sources = [[folder / f'lulc_{year}_final_30m.tif' for year in YEARS] for folder in folders]
    methods = []
    evaluation = [read_json(reports / f'{year}/{resolution}m/evaluation/evaluation.json')
                  for year, resolution in GRIDS]
    paired = read_json(reports / 'paired-classification-checks.json')
    accuracy, predictions, units = export_accuracy(public_api, batch_dir, outputs, reports, evaluation, paired, palette, standalone_run)

    def write(relative, data):
        path = public_api / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        indent = None if path.name == 'model_analysis.json' else 2
        path.write_text(json.dumps(data, ensure_ascii=False, indent=indent, allow_nan=False), encoding='utf-8')

    reference_grid = read_json(ROOT / 'data/processed/grids/grid_30m.json')
    for method, name, files in zip(
        ('baseline', 'optimized'), ('交付随机森林 · 19 维', 'SLIC + Stacking + DenseCRF · 22 维'), sources, strict=True
    ):
        maps = []
        masks = []
        for year, source in zip(YEARS, files, strict=True):
            with rasterio.open(source) as dataset:
                if (str(dataset.crs), dataset.width, dataset.height, list(dataset.transform.to_gdal())) != (
                    reference_grid['crs'], reference_grid['width'], reference_grid['height'], reference_grid['transform']
                ):
                    raise ValueError(f'分类图与 30 m 统计网格不匹配: {source}')
                pixels = dataset.read(1)
                masks.append(pixels > 0)
            relative = f'{batch_dir}/maps/{method}-{year}.png'
            path = public_api / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            Image.fromarray(palette[pixels]).save(path)
            maps.append({'year': year, 'path': relative, 'legend': legend})
        stats_dir = ROOT / 'outputs/tables' if method == 'baseline' else outputs / 'change_analysis/tables'
        scores = []
        for year, grid in zip(YEARS, evaluation[:len(YEARS)], strict=True):
            if method == 'baseline':
                old = read_json(ROOT / f'reports/accuracy/evaluation_{year}.json')
                training = read_json(ROOT / f'reports/accuracy/training_{year}.json')
                scores.append({
                    'year': year, 'oa': old['oa_final'], 'built_up_f1': old['built_up_f1_final'],
                    'feature_names': training['feature_names'],
                    'kappa': compute_kappa(old['matrix_final']), 'confusion': old['matrix_final'],
                    'n': old['total_samples'],
                    'coverage': sum(map(sum, old['matrix_final'])) / old['total_samples'],
                    'holdout_sha256': digest(ROOT / f'data/processed/samples/{year}/holdout.csv'),
                })
            else:
                final = next(item for item in grid['evaluations'] if item['model_id'] == 'obia_stacking')
                scores.append({
                    'year': year, 'holdout_sha256': final['holdout_id'], 'oa': final['oa'],
                    'feature_names': next(row['feature_names'] for row in accuracy['evaluations']
                                          if row['year'] == year and row['resolution_m'] == 30
                                          and row['model_id'] == 'obia_stacking'),
                    'kappa': final['kappa'], 'built_up_f1': final['class_metrics'][0]['f1'],
                    'n': final['sample_count'],
                    'coverage': sum(map(sum, final['confusion_matrix'])) / final['sample_count'],
                    'confusion': final['confusion_matrix'],
                })
        methods.append({
            # 指纹记录边界、网格及两期有效域，便于核对不同方法是否具备同口径的空间对比条件。
            'id': method, 'model_name': name, 'class_schema': 'xindu-lulc-four-classes',
            'classes': classes, 'years': YEARS, 'maps': maps, 'accuracy': scores,
            'expansion': read_expansion(stats_dir), 'drivers': [],
            'boundary_sha256': digest(ROOT / 'data/processed/boundaries/xindu_2021.gpkg'),
            'grid_sha256': digest(ROOT / 'data/processed/grids/grid_30m.json'),
            'comparison_mask_sha256': hashlib.sha256(np.logical_and(*masks).tobytes()).hexdigest(),
        })
    data = {'accuracy': accuracy, 'expansion': methods[1]['expansion'], 'method_comparison': {'methods': methods}}
    audit_path = reports / 'method-sensitivity-20261125.json'
    if audit_path.is_file():
        audit = read_json(audit_path)
        for row in audit['classification']:
            holdout_csv = reports / f"{row['year']}/30m/holdout/holdout_pixels.csv"
            if row['holdout_csv_sha256'] != digest(holdout_csv):
                raise ValueError('方法敏感性与当前留出样本不匹配')
        accuracy['sensitivity'] = audit['classification']
        data['expansion']['sensitivity'] = audit['area']
    candidate = outputs / 'change_analysis/rasters'
    boundary = ROOT / 'data/processed/boundaries/xindu_2021.gpkg'
    static = ROOT / 'data/processed/optimized_classification/static/terrain_hydro_30m.tif'
    changes = config['change_classes']
    change_palette = np.array([[0, 0, 0, 0],
                               *[[*bytes.fromhex(row['color'][1:]), 255] for row in changes]], dtype=np.uint8)
    with rasterio.open(outputs / '1992/30m/segments.tif') as ds:
        profile = ds.profile.copy()
    with rasterio.open(outputs / '2021/30m/segments.tif') as ds:
        if any(ds.profile[key] != profile[key] for key in ('crs', 'transform', 'width', 'height')):
            raise ValueError('两期的 30 米对象分类网格不一致')
    district = gpd.read_file(boundary, layer='study_area').to_crs(profile['crs']).geometry.union_all()
    plan = (*grid_weights(district, profile['transform'], (profile['height'], profile['width']), profile['crs']),
            profile['transform'], profile['crs'])
    totals = {uid: float(weights.sum()) / 1e6 for uid, _, _, weights in units}
    if predictions[1992].keys() != predictions[2021].keys():
        raise ValueError('两期 30 米模型清单不一致')
    model_results = {}
    for model, rows in accuracy['change_by_model'].items():
        print(f'计算 {model} 两期变化和空间专题', flush=True)
        first, last = (predictions[year][model] for year in YEARS)
        topics = compute_topics(first, last, boundary, static, accuracy['class_order'], rows, plan)
        expansion = expansion_by_model(rows, totals)
        associations = {metric: association_stats(model, metric, expansion['townships'], ASSOCIATION_FACTORS)
                        for metric in METRICS}
        topics['associations'] = associations
        rasters, downloads = export_model_files(public_api, batch_dir, model, first, last, profile,
                                                palette, change_palette, expansion, topics)
        model_results[model] = {
            'comparison_mask_sha256': hashlib.sha256(
                (np.isin(first, accuracy['class_order']) & np.isin(last, accuracy['class_order'])).tobytes()).hexdigest(),
            'expansion': expansion, 'associations': associations, 'layers': rasters, 'files': downloads,
            **{key: topics[key] for key in ('drivers', 'terrain', 'flood', 'landscape')},
        }
        if model == 'obia_stacking':
            data.update({key: topics[key] for key in ('transitions', 'terrain', 'flood', 'landscape', 'drivers', 'policies')})
    data['model_analysis'] = {'classes': classes, 'models': model_results, 'boundary_sha256': digest(boundary),
                              'grid_sha256': digest(ROOT / 'data/processed/grids/grid_30m.json')}
    for factor in data['drivers']['factors']:
        methods[1]['drivers'].append({
            'name': data['drivers']['factor_labels'][factor['factor']], 'q': factor['q'],
            'p_value': factor['p_permutation'],
        })
    data['layers'] = export_layers(public_api, batch_dir, candidate, boundary, palette, change_palette, {
        'class_legend': [{'code': row['code'], 'label': row['name'], 'color': row['color']} for row in classes],
        'change_legend': [{'code': row['code'], 'label': row['name'], 'color': row['color']} for row in changes],
    })
    resources = {}
    # 专题分别写入批次的 JSON。manifest 集中登记每个资源的路径和状态，页面按清单加载。
    for key, value in data.items():
        relative = f'{batch_dir}/{key}.json'
        write(relative, {'run_id': RUN_ID, 'data': value})
        resources[key] = ready(relative)
    files = [
        ('30 m 分类方法对照图', 'classification-comparison.png', reports / 'classification-comparison-30m.png', 'figure'),
        ('地形与水文因子图', 'terrain-hydrology.png', ROOT / 'reports/data/2026-11-19-terrain-hydro-qa.png', 'figure'),
        ('九街镇扩张统计', 'township-expansion.csv', outputs / 'change_analysis/tables/township_change_1992_2021.csv', 'table'),
        *[(f'{year} 年优化版分类', f'lulc-{year}.tif', candidate / f'lulc_{year}_final_30m.tif', 'raster') for year in YEARS],
        ('建设用地变化栅格', 'urban-change.tif', candidate / 'change_1992_2021_30m.tif', 'raster'),
        ('分类方法与采纳记录', 'classification-report.md', ROOT / 'docs/17-classification-comparison.md', 'report'),
        *[(title, key + '.json', public_api / resources[key]['path'], 'table') for key, title in [
            ('accuracy', '分类精度明细'), ('transitions', '地类转移明细'), ('terrain', '地形分带与重心明细'),
            ('flood', '河流缓冲带与 TWI 明细'), ('landscape', '耕地与景观明细'), ('drivers', '驱动因素明细'),
        ]],
    ]
    for row in accuracy['evaluations']:
        if row['model_id'] == 'object_extra_trees':
            source = public_api / row['raster_path']
            files.append((f"ExtraTrees 四分类 · {row['year']} 年 {row['resolution_m']} 米",
                          source.name, source, 'raster'))
    if 'object_extra_trees' in accuracy['transition_csv_by_model']:
        source = public_api / accuracy['transition_csv_by_model']['object_extra_trees']
        files.append(('ExtraTrees 地类转移 · 全区及九街镇（30 米）', source.name, source, 'table'))
    report = ROOT / 'reports/2026-11-25-xindu-classification-analysis.pdf'
    if report.is_file():
        files.insert(0, ('新都遥感分类与城市扩张分析报告', 'xindu-classification-analysis.pdf', report, 'report'))
    if audit_path.is_file():
        files.append(('分类与面积敏感性明细', 'method-sensitivity.json', audit_path, 'table'))
    relative = f'{batch_dir}/artifacts.json'
    write(relative, {'run_id': RUN_ID, 'data': export_artifacts(public_api, batch_dir, files)})
    resources['artifacts'] = ready(relative)
    if impervious_run is not None:
        resources['impervious'] = export_experiment(impervious_run, public_api, RUN_ID)
    write('manifest.json', {
        'contract_version': '1.0.0', 'profile': 'local-review',
        'project_id': 'xindu-urban-expansion', 'project_name': '新都区遥感城市扩张分析',
        'years': YEARS, 'boundary_year': 2021, 'expected_township_count': 9,
        'release_state': 'published', 'run_id': RUN_ID, 'published_at': None,
        'data_origin': 'observed', 'resources': resources,
    })
    print(f'{RUN_ID}: 导出 {len(resources)} 项本地成果资源到 {public_api}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=ROOT / 'web/public/api/v1')
    parser.add_argument('--impervious-run', type=Path, help='附带已完成的二分类实验目录')
    parser.add_argument('--standalone-run', type=Path, help='同一训练批次的独立对象分类器成果目录')
    args = parser.parse_args()
    export(args.out, args.impervious_run, args.standalone_run)
