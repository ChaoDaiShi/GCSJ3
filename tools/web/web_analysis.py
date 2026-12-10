"""Compute the local dashboard topics from the optimized 30 m classification."""

import math

import geopandas as gpd
import numpy as np
import rasterio
from pyproj import Transformer
from rasterio.features import rasterize
from scipy.ndimage import label

from rs_urban.detector import detect, discretize, q_statistic
from rs_urban.spatial import area_ellipse, make_grid, metric_crs, transition_polygons, zonal_factors

DISTRICT_ID = '510114'  # 新都区区级汇总使用的行政区划代码。
# 地形分区使用稳定的英文键写入结果，页面据此显示中文名称。
TERRAIN_LABELS = {
    'plain': '冲积平坝', 'terrace': '缓台地', 'low_hill': '低丘缓坡',
    'other': '其他地形', 'unknown': '地形缺测',
}
FACTOR_LABELS = {'elevation': '高程', 'slope': '坡度', 'twi': 'TWI', 'river_distance': '距河流中心线'}


def share(numerator, denominator):
    # 将同单位的数量或面积之比换算为百分数。没有分母时，结果为空值。
    return float(numerator / denominator * 100) if denominator else None


def transition_matrix(transitions, geometry, codes):
    # transitions 是双期均有效区域的土地转移面，geometry 是当前区或街镇边界。
    # 矩阵以平方千米记录相交面积。行对应 1992 年，列对应 2021 年，类别码 1–4 转为下标 0–3。
    clipped = transitions.geometry.intersection(geometry).area.to_numpy() / 1e6
    matrix = np.zeros((len(codes), len(codes)), dtype=float)
    np.add.at(matrix, (transitions.from_class.to_numpy() - 1,
                       transitions.to_class.to_numpy() - 1), clipped)
    return matrix


def patch_metrics(classes, observed, code, cell_km2):
    # classes 是当期分类图，observed 是该单元的共同有效像元掩膜，code 是目标类别码。
    # 八邻域包括对角相邻像元。连通区编号 0 代表背景，sizes 保存各斑块的像元数。
    patches, _ = label(observed & (classes == code), structure=np.ones((3, 3)))
    sizes = np.bincount(patches.ravel())[1:]
    total = int(observed.sum())
    return {
        # 数量为连通斑块个数，密度为每平方千米共同有效区的斑块数。
        # 最大斑块指数的分母是该单元全部共同有效像元数。
        'patch_count': len(sizes),
        'patch_density_per_km2': len(sizes) / (total * cell_km2) if total else None,
        'largest_patch_index_pct': share(int(sizes.max()) if sizes.size else 0, total),
    }


def terrain_for_unit(mask, first, last, added, zones, twi, distance, threshold, cell_km2):
    # mask 界定当前单元的共同有效范围。first/last 是两期类别，added 是新增建设掩膜。
    # zones 是地形分区码，twi 与 distance 分别为湿度指数和距河距离（米）。
    # threshold 是研究区 TWI 分位数阈值，cell_km2 是单像元面积。
    new_cells = int((mask & added).sum())
    terrain = []
    for index, key in enumerate(TERRAIN_LABELS, 1):
        count = int((mask & added & (zones == index)).sum())
        # added_km2 是本地形区新增面积。share_pct 以当前单元的全部新增建设面积为分母。
        terrain.append({'zone_id': key, 'added_km2': count * cell_km2, 'share_pct': share(count, new_cells)})
    flood = []
    for radius in (200, 500):
        # buffer 是累计距河范围，buffer_twi 是该范围与高 TWI 像元的交集。
        # 这些组合表达距河与相对湿润程度，工程洪水范围需另用水文水动力资料确定。
        corridor = mask & np.isfinite(distance) & (distance <= radius)
        for kind, zone in [('buffer', corridor), ('buffer_twi', corridor & (twi >= threshold))]:
            area = int(zone.sum())
            old = int((zone & (first == 1)).sum())
            new = int((zone & (last == 1)).sum())
            flood.append({
                # 面积按 1 km² = 100 ha 换算。两期占比都采用同一缓冲范围内的共同有效面积。
                # share_change_pp 是两期建设占比相减后的百分点，added_ha 只统计转入建设的部分。
                'buffer_m': radius, 'zone_type': kind, 'comparable_area_ha': area * cell_km2 * 100,
                'built_1992_ha': old * cell_km2 * 100 if area else None,
                'built_2021_ha': new * cell_km2 * 100 if area else None,
                'added_ha': int((zone & added).sum()) * cell_km2 * 100 if area else None,
                'built_share_1992_pct': share(old, area), 'built_share_2021_pct': share(new, area),
                'share_change_pp': share(new - old, area),
            })
    return terrain, flood


def compute_topics(candidate, boundary, static, codes, expected_area):
    # candidate 指向分类批次产物，boundary 是含区和街镇图层的 GPKG，static 是四波段协变量栅格。
    # codes 是四类的固定顺序，expected_area 是扩张模块给出的共同有效面积，用来核对转移矩阵。
    years = (1992, 2021)
    with rasterio.open(candidate / 'change_1992_2021_30m.tif') as ds:
        change, transform, crs = ds.read(1), ds.transform, ds.crs
    metric_crs(crs)
    classes = []
    for year in years:
        with rasterio.open(candidate / f'lulc_{year}_final_30m.tif') as ds:
            if (ds.transform, ds.crs, ds.shape) != (transform, crs, change.shape):
                raise ValueError('分类与建设变化不在同一网格')
            classes.append(ds.read(1))
    first, last = classes
    # 变化图编码为 0 无效、1 稳定建设、2 新增建设、3 建设转出、4 两期均非建设。
    # common 还要求各期都具有合法类别。面积换算使用投影网格像元宽高（米）。
    common = (change > 0) & np.isin(first, codes) & np.isin(last, codes)
    added = common & (change == 2)
    cell_km2 = abs(transform.a * transform.e) / 1e6
    district = gpd.read_file(boundary, layer='study_area').to_crs(crs).geometry.union_all()
    towns = gpd.read_file(boundary, layer='townships').to_crs(crs)
    units = [{'unit_id': DISTRICT_ID, 'name': '新都区'}] + [
        {'unit_id': str(row.unit_id), 'name': row.name} for row in towns.itertuples(index=False)
    ]
    zones_by_town = rasterize(
        # 街镇按像元中心赋码，0 是背景。转移面积另用矢量边界精确相交。
        [(geometry, index) for index, geometry in enumerate(towns.geometry, 1)],
        out_shape=common.shape, transform=transform, dtype='uint8',
    )
    transitions = transition_polygons(first, last, common, transform, crs, district)
    # 按起止类合并碎片，后续按相同的转移组合汇总。
    transitions = transitions.dissolve(by=['from_class', 'to_class'], as_index=False)
    with rasterio.open(static) as ds:
        if (ds.transform, ds.crs, ds.shape) != (transform, crs, change.shape):
            raise ValueError('地形水文与分类栅格网格不一致')
        elevation, slope, twi, distance = ds.read(masked=True).astype(float).filled(np.nan)
    threshold = float(np.quantile(twi[common & np.isfinite(twi)], 0.8))
    valid_terrain = np.isfinite(elevation) & np.isfinite(slope)
    # 阈值同时约束高程（米）与坡度（度）。5 代表缺测，4 代表未命中前三种组合。
    terrain_codes = np.select([
        ~valid_terrain, (slope >= 0) & (slope < 2) & (elevation >= 450) & (elevation < 505),
        (slope >= 2) & (slope < 5) & (elevation >= 505) & (elevation < 530),
        (slope >= 5) & (slope <= 15) & (elevation >= 530) & (elevation <= 602),
    ], [5, 1, 2, 3], default=4)
    transfer_rows, zone_stats, flood_rows, conversion, patterns = [], [], [], [], []
    for index, (unit, shape) in enumerate(zip(units, [district, *towns.geometry], strict=True)):
        unit_id = unit['unit_id']
        matrix = transition_matrix(transitions, shape, codes)
        area = float(matrix.sum())
        transfer_rows.append({'unit_id': unit_id, 'comparable_area_km2': area, 'matrix_km2': matrix.tolist()})
        conversion.append({
            # 类别 2（耕地）转到类别 1（建设用地）。新增总量取转入列，排除稳定建设格。
            # 目前缺少正式农田参考边界，对应叠置面积用空值表达。
            'unit_id': unit_id, 'cropland_to_built_km2': float(matrix[1, 0]),
            'share_of_added_pct': share(matrix[1, 0], matrix[1:, 0].sum()),
            'added_in_farmland_reference_km2': None,
        })
        mask = common & (zones_by_town > 0 if index == 0 else zones_by_town == index)
        for year, labels in zip(years, classes, strict=True):
            patterns.extend({'unit_id': unit_id, 'year': year, 'class_id': code,
                             **patch_metrics(labels, mask, code, cell_km2)} for code in codes)
        terrain, flood = terrain_for_unit(mask, first, last, added, terrain_codes, twi, distance, threshold, cell_km2)
        zone_stats.extend({'unit_id': unit_id, **row} for row in terrain)
        flood_rows.extend({'unit_id': unit_id, **row} for row in flood)
    if not math.isclose(transfer_rows[0]['comparable_area_km2'], expected_area, abs_tol=1e-5):
        raise ValueError('转移矩阵与扩张统计的共同有效面积不闭合')
    if not math.isclose(sum(row['comparable_area_km2'] for row in transfer_rows[1:]), expected_area, abs_tol=1e-5):
        raise ValueError('街镇转移面积与区级统计不闭合')

    points = [area_ellipse(transitions.loc[transitions[key] == 1].geometry.union_all())
              for key in ('from_class', 'to_class')]
    to_wgs84 = Transformer.from_crs(crs, 4326, always_xy=True)
    # coordinates 是地图使用的经纬度。area_ellipse 的半轴是标准差的根号 2 倍。
    # 椭圆轴的方位以正北为 0°，按轴的对称性归入 0–180°。
    centroids = [{
        'year': year, 'coordinates': to_wgs84.transform(point['x'], point['y']),
        'major_sd_m': point['semi_major_m'] / math.sqrt(2), 'minor_sd_m': point['semi_minor_m'] / math.sqrt(2),
        'azimuth_deg': (90 - point['angle_degrees_ccw_from_east']) % 180,
    } for year, point in zip(years, points, strict=True) if point]
    dx, dy = (points[1][axis] - points[0][axis] for axis in ('x', 'y'))

    # 500 m 格网先要求法定网格内共同有效覆盖率达到 80%。
    # make_grid 的 ueii 是按法定网格面积与年数归一后的值。乘年数并除覆盖率，得到
    # 新增面积 / 共同有效面积 × 100。这里沿用 ueii 字段名供地理探测器读取。
    construction = transitions.loc[transitions.change_id == 2, ['change_id', 'geometry']]
    observed = transitions.geometry.union_all()
    grid = make_grid(district, observed, construction, 500, years[1] - years[0], 0.8, crs)
    grid['ueii'] = grid['ueii'] * (years[1] - years[0]) / grid['coverage']
    arrays = dict(elevation=elevation, slope=slope, twi=twi, river_distance=distance)
    # 各因子的格网均值同样需要 80% 有效覆盖。探测器在因变量和四因子均完整的格网计算。
    grid = zonal_factors(grid, arrays, transform, common, 0.8)
    drivers = detect(grid, list(arrays), bins=5, permutations=199, seed=42)
    # 将分层数改成 4、5、6 时沿用同一组完整格网，使 q 的变化对应分层方案。
    complete = grid[grid.grid_id.astype(str).isin(drivers['grid_ids'])]
    sensitivity = [
        {'factor': name, 'bins': bins,
         'q': q_statistic(complete.ueii, discretize(complete[name], bins)[0])}
        for name in arrays for bins in (4, 5, 6)
    ]
    primary = {row['factor']: row['q'] for row in drivers['factors']}
    for row in sensitivity:
        if row['bins'] == 5 and not math.isclose(row['q'], primary[row['factor']], abs_tol=1e-12):
            raise ValueError('五级分层敏感性检查与主分析不一致')
    drivers['stratification_sensitivity'] = sensitivity
    profiles = {}
    for name in arrays:
        strata, edges = discretize(complete[name], 5)
        # 各层返回分位边界、格网数量和平均新增建设占比，用于结合 q 检查空间关联方向。
        profiles[name] = [
            {'lower': edges[index], 'upper': edges[index + 1] if len(edges) > 1 else edges[index],
             'grids': int(np.count_nonzero(strata == index)),
             'mean_added_share_pct': float(complete.loc[strata == index, 'ueii'].mean())}
            for index in np.unique(strata)
        ]
    drivers['strata_profiles'] = profiles
    return {
        # 每个专题记录自己的统计口径。unit_id 将区及街镇记录与地图单元关联。
        # displacement_m 是建设重心位移。bearing_deg 是完整圆周上的迁移方位角，从正北顺时针计算。
        'transitions': {'from_year': years[0], 'to_year': years[1], 'class_order': codes, 'units': units, 'rows': transfer_rows},
        'terrain': {'units': units, 'zone_stats': zone_stats, 'centroids': centroids, 'zone_labels': TERRAIN_LABELS,
                    'displacement_m': math.hypot(dx, dy), 'bearing_deg': math.degrees(math.atan2(dx, dy)) % 360},
        'flood': {'units': units, 'buffer_distances_m': [200, 500], 'waterway_source_id': 'HydroRIVERS v1.0',
                  'twi_threshold': threshold, 'twi_threshold_method': '研究区共同有效像元 TWI 的第 80 百分位',
                  'rows': flood_rows},
        'landscape': {'units': units, 'connectivity': 8, 'farmland_reference': None, 'conversion': conversion, 'patterns': patterns},
        'drivers': {**drivers, 'grid_size_m': 500, 'dependent_metric': 'added_share_of_comparable_pct',
                    'sample_count': drivers['n'], 'factor_labels': FACTOR_LABELS},
        'policies': {
            # 事件保留可查时间和来源。overlays 存放具备坐标和适用时间的政策区叠置结果。
            'events': [
                {'event_id': 'xindu-district-2001', 'title': '国务院批复撤销新都县、设立新都区', 'start_year': 2001,
                 'description': '国函〔2001〕149号，11月15日批复，沿用原新都县行政区域。',
                 'source_url': 'https://zh.wikisource.org/wiki/国务院关于同意四川省撤销新都县设立成都市新都区的批复'},
                {'event_id': 'metro-2018', 'title': '成都轨道交通 3 号线二、三期开通', 'start_year': 2018,
                 'description': '按成都轨道交通集团披露，开通时间为 12 月 26 日。',
                 'source_url': 'https://static.sse.com.cn/disclosure/bond/announcement/company/c/new/2025-03-13/242561_20250313_6SD5.pdf'},
                {'event_id': 'spatial-plan-2024', 'title': '省政府批复新都区国土空间总体规划', 'start_year': 2024,
                 'description': '规划期限 2021—2035 年，批复在两期影像观测结束以后。',
                 'source_url': 'https://www.sc.gov.cn/10462/zfwjts/2024/11/7/750e8287ad204ef19c686d08341ce622/files/川府函269号公开版.pdf'},
            ],
            'overlays': [], 'overlay_note': '仍需带坐标系、适用年份与来源说明的正式功能区边界。',
        },
    }
