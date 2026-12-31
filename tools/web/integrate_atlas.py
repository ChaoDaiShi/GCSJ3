"""把现有图志与同网格实景分类发布到同一目录，重建同批次的交互统计快照。"""
import argparse
import json
from pathlib import Path
import shutil
import sys
from uuid import uuid4

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'src'))
from rs_urban.web_analysis import create_snapshot


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False), encoding='utf-8')


def combine(atlas, source):
    origin = atlas / 'api/v1'
    old, model = read(origin / 'manifest.json'), read(source / 'manifest.json')
    if old['years'] != model['years'] or old['boundary_year'] != model['boundary_year']:
        raise ValueError('图志与分类结果的观测期或区界年份不一致')
    batch = old['run_id'] + '-' + uuid4().hex[:8]
    site = atlas / 'unified'
    api, db = site / 'api/v1', site / 'database'
    db.mkdir(parents=True, exist_ok=True)
    resources = {}
    payloads = {}
    # 保留源批次的相对资源路径，图志面板、统计和光谱共用新的发布号。
    for key, entry in model['resources'].items():
        resources[key] = entry
        if entry['status'] != 'ready':
            continue
        payload = read(source / entry['path'])
        if payload['run_id'] != model['run_id']:
            raise ValueError(f'{key} 与模型批次不一致')
        payloads[key] = payload['data']
    analysis = payloads['model_analysis']
    scores = payloads['accuracy']
    methods, grids = [], {}
    for key, item in analysis['models'].items():
        pair = [r for r in scores['evaluations'] if r['model_id'] == key and r['resolution_m'] == 30]
        rows = scores['change_by_model'][key]
        if sorted(r['year'] for r in pair) != old['years'] or len(rows) != 1 + old['expected_township_count']:
            raise ValueError(f'{key} 缺两期精度或区街镇统计')
        if abs(rows[0]['net_km2'] - item['expansion']['district']['net_km2']) > 1e-6:
            raise ValueError(f'{key} 转移与扩张统计不一致')
        methods.append(dict(id=key, model_name=key, classes=analysis['classes'], expansion=item['expansion'],
                            accuracy=[dict(year=r['year'], confusion=r['confusion_matrix'],
                                           holdout_sha256=r['holdout_id'], feature_names=r['feature_names']) for r in pair]))
        d = item['drivers']
        table = pd.DataFrame(dict(grid_id=d['grid_ids'], ueii=d['added_share_pct'], **d['grid_values']))
        grids[key] = (table, list(d['grid_values']), dict(factor_bins=5, permutations=d['permutations'], seed=d['seed']))
    for year in old['years']:
        ids = {r['holdout_id'] for r in scores['evaluations'] if r['year'] == year and r['resolution_m'] == 30}
        if len(ids) != 1:
            raise ValueError(f'{year} 模型留出集不同')
    archive = read(origin / old['resources']['atlas']['path'])['data']
    archive['model_batch'] = model['run_id']
    archive['archive_batch'] = old['run_id']
    archive['reference_area'] = read(origin / old['resources']['expansion']['path'])['data']
    # 同批次只向浏览器公开图件及汇总数据。逐像元数组和 SQLite 留在站点外。
    for path in source.rglob('*'):
        if path.is_file() and path.name != 'manifest.json':
            target = api / path.relative_to(source)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
    for key, value in payloads.items():
        write(api / resources[key]['path'], dict(run_id=batch, data=value))
    resources['atlas'] = dict(path=f'runs/{batch}/atlas.json', status='ready', reason=None)
    write(api / resources['atlas']['path'], dict(run_id=batch, data=archive))
    # 四期演变来自独立的分期报告，沿用原图志的数据状态和统一站点的批次号。
    if 'multiyear' in old['resources']:
        entry = old['resources']['multiyear']
        resources['multiyear'] = entry.copy()
        if entry['status'] == 'ready':
            periods = read(origin / entry['path'])
            if periods['run_id'] != old['run_id']:
                raise ValueError('四期演变与原图志批次不一致')
            rel = f'runs/{batch}/multiyear.json'
            write(api / rel, dict(run_id=batch, data=periods['data']))
            resources['multiyear']['path'] = rel
    shutil.copytree(origin / 'runs' / old['run_id'] / 'figures', api / 'runs' / batch / 'figures')
    shutil.copyfile(atlas / 'database' / (old['run_id'] + '.npy'), db / (batch + '.npy'))
    create_snapshot(db / (batch + '.sqlite'), methods, grids)
    write(api / 'manifest.json', dict(old, run_id=batch, profile='xindu-atlas', resources=resources))
    print(f'{batch} · {len(methods)} 个模型 · {len(resources)} 项资源')


if __name__ == '__main__':
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument('--atlas', type=Path, default=ROOT/'outputs/atlas')
    args.add_argument('--source', type=Path, default=ROOT/'web/public/api/v1')
    options = args.parse_args()
    combine(options.atlas, options.source)
