"""从标签冻结到模型对照，按年份管理不透水面样本、预测图和变化统计。"""

import hashlib
import json
from pathlib import Path

import geopandas as gpd
import joblib
import numpy as np
import pandas as pd
import rasterio as rio
import shapely
from rasterio.features import rasterize, shapes
from scipy import ndimage as ndi
from shapely.geometry import box, shape

from .inputs import (WORLDCOVER_CODES, binary_classes, grid_from_aoi, load_scene,
                     read_category, worldcover_fractions, write_tif)
from .labels import consensus, sample_patches, sample_strata, split_blocks
from .diagnostics import training_review_order, weak_diagnostics
from .models import (AGREEMENT_MEMBERS, BASE_FEATURES, CONTEXT_FEATURES, CONTEXT_MODELS, SPECTRAL, agreement_map, change_codes,
                     fit_model, predict, predictors, scores)

BLOCK_FILE = "frozen_blocks.gpkg"
WEAK_FILE = "weak_training.gpkg"
REVIEW_FILE = "review_points.gpkg"


def json_out(path, value):
    """按批次写出可供后续步骤读取的 JSON 记录。"""
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def sha(path):
    """生成文件内容指纹，用于追踪冻结样本及输入版本。"""
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def points(rows, grid, **attrs):
    """把栅格行列号转换为像元中心坐标，并保留可重复定位的点号。"""
    r, c = np.array(list(rows), dtype="int32").reshape(-1, 2).T
    transform = grid["transform"]
    x, y = transform.c + (c + 0.5) * transform.a, transform.f + (r + 0.5) * transform.e
    return gpd.GeoDataFrame(dict(point_id=[f"r{i:04d}c{j:04d}" for i, j in zip(r, c)],
                                 row=r, col=c, x_m=x, y_m=y, **attrs),
                            geometry=gpd.points_from_xy(x, y), crs=grid["crs"])


def write_layer(frame, path, name):
    """按指定图层名保存带空间位置的记录。"""
    frame.to_file(path, layer=name, driver="GPKG", index=False)


def review_points(rows, grid, date_first=None, date_last=None):
    """按可用影像时期建立判读字段，空值表示尚未判读，零表示无法确定。"""
    result = points(rows, grid)
    years = [1992] if date_last is None else [2021] if date_first is None else [1992, 2021]
    dates = {1992: date_first, 2021: date_last}
    for year in years:
        result[f"image_{year}"] = dates[year]
        result[f"ref_{year}"] = pd.array([None]*len(result), dtype="Int32")
        result[f"cover_{year}"] = pd.Series("", index=result.index)
        result[f"evidence_{year}"] = pd.Series("", index=result.index)
    return result


def read_inputs(data, cfg):
    """以研究区栅格为基准读取配置列出的观测景，并记录各景原文件摘要。"""
    grid, study = grid_from_aoi(data / "processed/grids/aoi_30m.tif")
    scenes = {}
    for key, scene in cfg["scenes"].items():
        sr, valid, info = load_scene(data / scene["path"], grid, study, scene["date"])
        info["directory"] = scene["path"]
        info["files_sha256"] = {p.name: sha(p) for p in sorted((data / scene["path"]).iterdir())
                                if p.suffix.lower() in {".tif", ".txt"}}
        scenes[key] = (sr, valid, info)
    return grid, study, scenes


def labels_for(data, cfg, grid):
    """对齐公开地表图，返回分年 CLCD 二分类图、源产品数组、共识标签与依据。"""
    raw = {}
    evidence = {}
    for name, spec in cfg["labels"].items():
        file = data / spec["path"]
        raw[name] = (worldcover_fractions(file, grid) if name == "worldcover_2021"
                     else read_category(file, grid))
        with rio.open(file) as ds:
            evidence[name] = {**spec, "source_crs": str(ds.crs), "resolution": list(ds.res),
                              "local_sha256": sha(file), "source_asset": ds.tags().get("source_url")}
    clcd = {year: binary_classes(raw[f"clcd_{year}"], "clcd") for year in (1992, 2021)}
    glc = {year: binary_classes(raw[f"glc_{year}"], "glc") for year in (1990, 1995, 2021)}
    wc = raw["worldcover_2021"]
    # 1992 年用前后两期 GLC 与当年 CLCD 共同取样，2021 年加入 WorldCover 建成区比例。
    frac = wc[WORLDCOVER_CODES.index(50)]
    results = {
        1992: consensus([clcd[1992], glc[1990], glc[1995]]),
        2021: consensus([clcd[2021], glc[2021]], frac, wc.sum(axis=0), purity=cfg["esa_purity"]),
    }
    return clcd, raw, results, evidence


def prepare(data, out, cfg):
    """划定空间块、筛选弱标签并生成供后续训练和人工盲判使用的固定批次。"""
    grid, study, scenes = read_inputs(data, cfg)
    clcd, raw, consensus_by_year, evidence = labels_for(data, cfg, grid)
    out.mkdir(parents=True, exist_ok=False)
    for key, (sr, qa, _) in scenes.items():
        write_tif(out / f"landsat_sr_{key}.tif", sr, grid, -9999, SPECTRAL)
        write_tif(out / f"qa_valid_{key}.tif", np.where(study, qa, 255).astype("uint8"), grid, 255)
    size, seed = cfg["block_pixels"], cfg["seed"]
    blocks, holdout, training = split_blocks(study, size, cfg["guard_pixels"], seed,
                                              cfg["holdout_fraction"])
    geom = []
    tf = grid["transform"]
    width = 1 + (study.shape[1] - 1) // size
    for block_id in np.unique(blocks[study]):
        row, col = divmod(int(block_id), width)
        x0, y0 = tf * (col*size, row*size)
        x1, y1 = tf * (min((col+1)*size, study.shape[1]), min((row+1)*size, study.shape[0]))
        geom.append(dict(block_id=int(block_id), split="holdout" if np.any(holdout & (blocks == block_id))
                         else "train", geometry=box(x0, y1, x1, y0)))
    write_layer(gpd.GeoDataFrame(geom, crs=grid["crs"]), out / BLOCK_FILE, "blocks")
    write_tif(out / "spatial_split.tif", np.where(study, np.where(holdout, 2, np.where(training, 1, 3)), 0)
              .astype("uint8"), grid, 0)
    site_reports = {}
    dates = {year: scenes[str(year)][2]["acquired"] for year in (1992, 2021)}
    valid_by_year = {}
    difficult_by_year = {}
    for year in (1992, 2021):
        sr, valid, _ = scenes[str(year)]
        basic, _, valid = predictors(sr, valid)
        valid_by_year[year] = valid
        agreed, votes = consensus_by_year[year]
        # 只在可训练位置抽取共识点。来源和斑块编号随点保存，供空间验证追溯。
        picks = sample_patches(np.where(study, agreed, 0), training & valid,
                               cfg["patch_cap"], seed + year, cfg["spacing_pixels"])
        r, c, patch = np.array(picks, dtype="int32").reshape(-1, 3).T
        sources = ("clcd,glc1990,glc1995" if year == 1992 else "clcd,glc2021,worldcover")
        attrs = dict(year=year, image_date=dates[year], label_code=agreed[r, c], patch_id=patch,
                     block_id=blocks[r, c], sources=sources, agree_n=votes[r, c],
                     label_status="weak_map_consensus", clcd_code=raw[f"clcd_{year}"][r, c])
        if year == 1992:
            attrs.update(glc_1990=raw["glc_1990"][r, c], glc_1995=raw["glc_1995"][r, c])
        else:
            wc = raw["worldcover_2021"]
            attrs.update(glc_2021=raw["glc_2021"][r, c], esa_imp=wc[4, r, c],
                         esa_valid=wc[:, r, c].sum(axis=0))
            write_tif(out / "worldcover_class_fractions_2021.tif",
                      np.where(study[None], wc, -1), grid, -1, tuple(map(str, WORLDCOVER_CODES)))
        write_layer(points(zip(r, c), grid, **attrs), out / WEAK_FILE, f"weak_{year}")
        write_tif(out / f"clcd_binary_{year}.tif", np.where(study, clcd[year], 0), grid, 0)
        write_tif(out / f"consensus_{year}.tif", np.where(study, agreed, 0), grid, 0)
        near_positive = ndi.binary_dilation(clcd[year] == 1, iterations=2)
        bsi = basic[..., 9]
        bare_signal = bsi > np.quantile(bsi[valid], 0.85)
        difficult = valid & ((agreed == 0) | ((agreed == 2) & near_positive) | bare_signal)
        difficult_by_year[year] = difficult
        priority = np.where(agreed == 0, 1, np.where(bare_signal, 2, 3))
        unused = training & difficult
        unused[r, c] = False
        to_review = sample_strata(priority, unused, blocks, cfg["train_review_per_stratum"], seed + year)
        train_frame = review_points([(a, b) for a, b, *_ in to_review], grid,
                                    dates[year] if year == 1992 else None,
                                    dates[year] if year == 2021 else None)
        train_frame["block_id"] = [v[2] for v in to_review]
        write_layer(train_frame, out / REVIEW_FILE, f"training_difficult_{year}")
        trees = [51, 52, 61, 62, 71, 72, 81, 82, 91, 92]
        glc_tree = np.isin(raw["glc_1990"], trees) & np.isin(raw["glc_1995"], trees) if year == 1992 else (
            np.isin(raw["glc_2021"], trees) & (raw["worldcover_2021"][0] >= cfg["esa_purity"]))
        site_reports[year] = dict(valid_features=int(valid.sum()), inventory={
            str(code): int((valid & (agreed == code)).sum()) for code in (0, 1, 2)},
            weak_train_n={str(code): int((agreed[r, c] == code).sum()) for code in (1, 2)},
            weak_train_blocks=int(len(np.unique(blocks[r, c]))),
            weak_train_patches=int(len(np.unique(patch))),
            strict_tree_candidates=int((valid & (raw[f"clcd_{year}"] == 2) & glc_tree).sum()),
            training_review_points=len(train_frame))
    strata = change_codes(clcd[1992], clcd[2021])
    common = valid_by_year[1992] & valid_by_year[2021]
    picked = sample_strata(strata, holdout & common, blocks, cfg["holdout_per_stratum"], seed)
    frozen_design = points([(a, b) for a, b, *_ in picked], grid,
                           block_id=[v[2] for v in picked], stratum=[v[3] for v in picked],
                           stratum_pixels=[v[4] for v in picked], stratum_sample=[v[5] for v in picked])
    frozen_design.drop(columns="geometry").to_csv(out / "frozen_holdout_design.csv", index=False)
    blind = review_points(zip(frozen_design.row, frozen_design.col), grid, dates[1992], dates[2021])
    blind["block_id"] = frozen_design.block_id
    write_layer(blind, out / REVIEW_FILE, "holdout_blind")
    for year in (1992, 2021):
        occupied = np.zeros_like(holdout)
        occupied[blind.row, blind.col] = True
        cases = sample_strata((consensus_by_year[year][0] == 0).astype("uint8"),
                              holdout & difficult_by_year[year] & ~occupied, blocks,
                              cfg["holdout_difficult_per_stratum"], seed + year)
        hard = review_points([(a, b) for a, b, *_ in cases], grid, dates[1992], dates[2021])
        hard["block_id"] = [v[2] for v in cases]
        write_layer(hard, out / REVIEW_FILE, f"holdout_difficult_{year}")
    manifest = dict(scene_info={k: v[2] for k, v in scenes.items()}, source_labels=evidence,
                    aoi_pixels=int(study.sum()),
                    coverage={k: float(v[1].sum()/study.sum()) for k, v in scenes.items()},
                    joint_coverage={k: float((scenes["1992"][1] & scenes[k][1]).sum()/study.sum())
                                    for k in scenes if k != "1992"},
                    by_year=site_reports, holdout_n=len(blind),
                    holdout_blocks=int(np.unique(blocks[holdout]).size), parameters=cfg,
                    frozen_sha256={name: sha(out/name) for name in
                                   (BLOCK_FILE, WEAK_FILE, "spatial_split.tif", "frozen_holdout_design.csv")})
    json_out(out / "preparation.json", manifest)
    return manifest


def read_review(path, layer, year, split, expected, design=None):
    """按年份和分区读取已确认结果。主盲判点还需与原抽样设计逐点对应。"""
    data = gpd.read_file(path, layer=layer)
    if design is not None:
        frozen = design.set_index("point_id")
        if not data.point_id.is_unique or set(data.point_id) != set(frozen.index):
            raise ValueError("盲审主样本点 ID 必须与冻结设计完全对应")
        reference = frozen.loc[data.point_id]
        same_grid = np.array_equal(data[["row", "col", "block_id"]].to_numpy(),
                                   reference[["row", "col", "block_id"]].to_numpy())
        xy = np.column_stack((data.geometry.x, data.geometry.y))
        if not same_grid or not np.allclose(xy, reference[["x_m", "y_m"]], rtol=0, atol=0.01):
            raise ValueError("盲审点位置已偏离冻结设计")
    r, c = data.row.to_numpy(int), data.col.to_numpy(int)
    if (np.any(r < 0) or np.any(c < 0) or np.any(r >= split.shape[0]) or np.any(c >= split.shape[1])
            or not data.point_id.is_unique or not np.all(split[r, c] == expected)
            or not data.point_id.eq([f"r{i:04d}c{j:04d}" for i, j in zip(r,c)]).all()):
        raise ValueError(f"判读点与冻结网格不一致：{layer}")
    label = data[f"ref_{year}"]
    if not label.dropna().isin((0, 1, 2)).all():
        raise ValueError(f"存在未知判读类别：{layer}")
    confirmed = label.isin((1, 2))
    if data.loc[confirmed, f"evidence_{year}"].fillna("").str.strip().eq("").any():
        raise ValueError(f"已确认的点需要填写同期依据：{layer}")
    return data[confirmed].copy()


def vector_classes(path, arr, grid, district, date=None):
    """把类别或变化栅格的连通区域转为可供 GIS 读取的地物面。"""
    values, geoms = [], []
    for geom, code in shapes(arr, mask=(arr > 0) & (arr != 255), transform=grid["transform"]):
        values.append(int(code))
        geoms.append(shape(geom))
    if not geoms:
        return
    frame = gpd.GeoDataFrame({"code": values}, geometry=geoms, crs=grid["crs"])
    if date is not None:
        frame["obs_date"] = date
    frame = frame.clip(district, keep_geom_type=True)
    frame.to_file(path, encoding="UTF-8", index=False)


def area_units(data, grid, study):
    """为各行政单元准备像元索引与面积权重，边界格仅计落在单元内的部分。"""
    townships = gpd.read_file(data / "processed/boundaries/xindu_2021.gpkg", layer="townships").to_crs(grid["crs"])
    district = gpd.read_file(data / "processed/boundaries/xindu_2021.gpkg", layer="study_area").to_crs(grid["crs"])
    full = district.geometry.union_all()
    units = [("510114", "新都区", full)] + [(row.unit_id, row["name"], row.geometry.intersection(full))
                                          for _, row in townships.iterrows()]
    tf = grid["transform"]
    out = []
    for unit_id, name, geom in units:
        inside = rasterize([(geom, 1)], out_shape=study.shape, transform=tf).astype(bool)
        edge = rasterize([(geom.boundary, 1)], out_shape=study.shape,
                         transform=tf, all_touched=True).astype(bool)
        rr, cc = np.nonzero(edge)
        weights = inside.astype("float64") * abs(tf.a * tf.e)
        x0, y1 = tf.c + cc * tf.a, tf.f + rr * tf.e
        cells = shapely.box(x0, y1 + tf.e, x0 + tf.a, y1)
        weights[rr, cc] = shapely.area(shapely.intersection(cells, geom))
        if not np.isclose(weights.sum(), geom.area, atol=1e-4):
            raise ValueError(f"公共网格未覆盖街镇完整几何：{unit_id}")
        idx = np.flatnonzero(weights)
        out.append((unit_id, name, idx, weights.flat[idx]))
    return full, out


def summarize_change(change, units, experiment):
    """分单元汇总新增、减少和稳定等变化状态的图上面积。"""
    names = ("missing", "stable_nonimpervious", "gain", "loss", "stable_impervious", "uncertain")
    rows = []
    for unit_id, name, ids, weights in units:
        codes = change.flat[ids]
        bin_km2 = np.bincount(np.where(codes == 255, 0, codes), weights, minlength=6) / 1e6
        area = bin_km2.sum()
        comparable = bin_km2[1:5].sum()
        rows.append(dict(experiment=experiment, unit_id=unit_id, name=name, area_km2=area,
                         **{f"{key}_km2": bin_km2[i] for i, key in enumerate(names)},
                         observed_coverage_pct=100*(area-bin_km2[0])/area,
                         classifiable_coverage_pct=100*comparable/area,
                         net_gain_km2=bin_km2[2]-bin_km2[3]))
    return rows


def gain_review_areas(unit_tables):
    """从基线新增面积扣除多模型一致新增部分，按待核查面积排序。"""
    gains = unit_tables.pivot(index=["unit_id", "name"], columns="experiment", values="gain_km2")
    result = gains[["A_rf_spectral", "E_agreement"]].rename(columns={
        "A_rf_spectral": "baseline_gain_km2", "E_agreement": "agreed_gain_km2"})
    result["review_km2"] = result.baseline_gain_km2 - result.agreed_gain_km2
    return result.sort_values("review_km2", ascending=False).reset_index()


def export_training_queue(review_file, split, out):
    """整理训练区复核清单，保留与抽样点对应的编号。"""
    queues = []
    for year in (1992, 2021):
        candidates = gpd.read_file(review_file, layer=f"training_difficult_{year}")
        xy = list(zip(candidates.geometry.x, candidates.geometry.y))
        vectors = []
        for method in AGREEMENT_MEMBERS:
            with rio.open(out/f"{method}_{year}_score.tif") as ds:
                vectors.append(np.fromiter((point[0] for point in ds.sample(xy)), dtype="float32"))
        queues.append(training_review_order(candidates, split, vectors, year))
    pd.concat(queues, ignore_index=True).to_csv(out/"training_review_order.csv", index=False, encoding="utf-8-sig")


def validate_labels(out, paths_by_year, maps_by_year, reviews, difficult, name):
    """在人工判读点提取各方案结果，分别统计主样本和困难样本的表现。"""
    rows = []
    for year, maps in maps_by_year.items():
        refs = reviews[year]
        tricky = difficult[year]
        for subset, frame in (("blind", refs), ("difficult", tricky)):
            y = frame[f"ref_{year}"].to_numpy(int)
            rr, cc = frame.row.to_numpy(int), frame.col.to_numpy(int)
            alternatives = {"clcd": paths_by_year[year], **maps}
            common = np.logical_and.reduce([np.isin(arr[rr, cc], (1,2)) for arr in alternatives.values()])
            is_bare = (frame[f"cover_{year}"].isin(("bare", "construction", "harvest")) & (y == 2)).to_numpy()
            for method, arr in alternatives.items():
                prediction = arr[rr, cc]
                for block in [-1, *sorted(frame.block_id.unique())]:
                    in_block = np.ones(len(y), bool) if block == -1 else frame.block_id.to_numpy() == block
                    chosen = common & in_block
                    entry = scores(y[in_block], prediction[in_block])
                    paired = scores(y[chosen], prediction[chosen])
                    negative = is_bare & in_block & np.isin(prediction, (1, 2))
                    entry.update(year=year, method=method, subset=subset, block_id=block,
                                 reference_labeled=int(in_block.sum()),
                                 common_scored=paired["scored"], common_f1=paired["f1"],
                                 bare_negative=int(negative.sum()),
                                 bare_false_positive=int(np.sum(negative & (prediction == 1))),
                                 bare_false_positive_rate=(float(np.mean(prediction[negative] == 1))
                                                           if negative.any() else None))
                    rows.append(entry)
    pd.DataFrame(rows).to_csv(out/name, index=False, encoding="utf-8-sig")


def change_checks(out, design, reviews, changes):
    """用两期均可用的人工参考记录核对变化类别。"""
    paired = reviews[1992][["point_id", "ref_1992"]].merge(
        reviews[2021][["point_id", "ref_2021"]], on="point_id").merge(design, on="point_id")
    actual = change_codes(paired.ref_1992.to_numpy(int), paired.ref_2021.to_numpy(int))
    records = []
    for method, mapped in changes.items():
        predicted = mapped[paired.row.to_numpy(int), paired.col.to_numpy(int)]
        for block in [-1, *sorted(paired.block_id.unique())]:
            within = np.ones(len(paired), bool) if block == -1 else paired.block_id.to_numpy() == block
            usable = within & np.isin(predicted, (1,2,3,4))
            y = np.where(actual == 2, 1, 2)
            binary = np.where(usable, np.where(predicted == 2, 1, 2),
                              np.where(predicted == 5, 3, 0))
            entry = scores(y[within], binary[within])
            records.append(dict(experiment=method, block_id=block,
                                reference_labeled=int(within.sum()), **entry))
    pd.DataFrame(records).to_csv(out/"block_gain_scores.csv", index=False, encoding="utf-8-sig")


def run(data, batch, out, review_file=None):
    """按年份拟合并保存分类器，生成逐模型分数、地图、空间诊断和变化统计。
    训练使用冻结批次的弱标签。只有训练区内符合条件的人工困难负例才会
    补入相应实验；留出判读只供评价。返回本次运行的汇总记录。
    """
    frozen = json.loads((batch/"preparation.json").read_text(encoding="utf-8"))
    for filename, expected in frozen["frozen_sha256"].items():
        if sha(batch/filename) != expected:
            raise ValueError(f"冻结的样本资产已改变：{filename}")
    cfg = frozen["parameters"]
    grid, study, scenes = read_inputs(data, cfg)
    if {k:v[2] for k,v in scenes.items()} != frozen["scene_info"]:
        raise ValueError("影像已改变；需要新批次，不能沿用旧判读设计")
    with rio.open(batch/"spatial_split.tif") as ds:
        split = ds.read(1)
    review_file = review_file or batch/REVIEW_FILE
    design = pd.read_csv(batch/"frozen_holdout_design.csv")
    reviews = {y: read_review(review_file, "holdout_blind", y, split, 2, design) for y in (1992, 2021)}
    difficult = {y: read_review(review_file, f"holdout_difficult_{y}", y, split, 2) for y in (1992, 2021)}
    out.mkdir(parents=True, exist_ok=False)
    district, units = area_units(data, grid, study)
    hard_by_year, quality_by_year, clcd_by_year, status, sensitivity = {}, {}, {}, {}, {}
    development_points, development_metrics = [], []
    for y in (1992, 2021):
        sr, observed, metadata = scenes[str(y)]
        basic, enriched, valid = predictors(sr, observed)
        weak = gpd.read_file(batch/WEAK_FILE, layer=f"weak_{y}")
        hard_points = read_review(review_file, f"training_difficult_{y}", y, split, 1)
        hard_points = hard_points[hard_points[f"ref_{y}"].eq(2) &
                                  hard_points[f"cover_{y}"].isin(("bare","construction","harvest"))]
        wr, wc = weak.row.to_numpy(int), weak.col.to_numpy(int)
        if not np.all(valid[wr, wc] & (split[wr, wc] == 1)):
            raise ValueError(f"弱标签进入了保留区域或无效影像：{y}")
        h = hard_points[~hard_points.point_id.isin(weak.point_id)]
        hr, hc = h.row.to_numpy(int), h.col.to_numpy(int)
        valid_h = valid[hr, hc]
        hr, hc = hr[valid_h], hc[valid_h]
        r, c = np.r_[wr, hr], np.r_[wc, hc]
        # A 只包含弱标签，B 还允许追加经过人工确认的训练区困难负例。
        A = weak.label_code.to_numpy(int)
        B = np.r_[A, np.full(len(hr),2,int)]
        status[y] = dict(weak_n=len(weak), added_difficult_negatives=len(hr),
                         hard_negative_ablation="run" if len(hr) else "pending_manual_labels",
                         blind_confirmed=len(reviews[y]), difficult_confirmed=len(difficult[y]))
        points_oof, metrics_oof = weak_diagnostics(weak, basic, enriched, y, cfg["seed"], cfg["certainty"])
        development_points.append(points_oof)
        development_metrics.extend(metrics_oof)
        manual_groups = -1 - h.block_id.to_numpy(int)[valid_h]
        patch_ids = np.r_[weak.patch_id.to_numpy(int), manual_groups]
        experiments = {"A_rf_spectral": ("rf", basic, wr, wc, A)}
        if len(hr):
            experiments["B1_rf_hard_negatives"] = ("rf", basic, r, c, B)
        for method, algorithm in CONTEXT_MODELS.items():
            experiments[method] = (algorithm, enriched, r, c, B)
        hard_by_year[y], quality_by_year[y] = {}, {}
        for name, (algorithm, matrix, rr, cc, codes) in experiments.items():
            balanced = name == "D_rf_patch_context"
            # 只有 D 按斑块分摊样本权重，其他邻域模型使用相同的特征列与训练坐标。
            model = fit_model(algorithm, matrix[rr,cc], codes, cfg["seed"],
                              patch_ids if balanced else None)
            hard, quality, probability = predict(model, matrix, valid, study, cfg["certainty"])
            write_tif(out/f"{name}_{y}_class.tif", quality, grid, 255)
            write_tif(out/f"{name}_{y}_score.tif", probability, grid, -9999)
            if name in ("A_rf_spectral", "C_xgboost_context", "F_extra_trees_context"):
                vector_classes(out/f"{name}_{y}.shp", quality, grid, district, metadata["acquired"])
            weighting = "class_and_patch" if balanced else "class"
            if algorithm == "knn":
                weighting = "distance"
            joblib.dump(dict(estimator=model, year=y, scene=metadata["product_id"],
                             weighting=weighting,
                             certainty=cfg["certainty"],
                             features=BASE_FEATURES if matrix is basic else CONTEXT_FEATURES,
                             hard_negatives=0 if name == "A_rf_spectral" else len(hr)),
                        out/f"{name}_{y}.joblib")
            hard_by_year[y][name], quality_by_year[y][name] = hard, quality
        # 一致性方案直接合并已拒判的三幅地图，不需要额外拟合分类器。
        agreement = agreement_map([quality_by_year[y][method] for method in AGREEMENT_MEMBERS])
        quality_by_year[y]["E_agreement"] = agreement
        write_tif(out/f"E_agreement_{y}_class.tif", agreement, grid, 255)
        with rio.open(batch/f"clcd_binary_{y}.tif") as ds:
            clcd_by_year[y] = ds.read(1)
        if y == 2021:
            sr_w, mask_w, meta_w = scenes["2021_winter"]
            winter_base, _, winter_valid = predictors(sr_w, mask_w)
            paired_train = winter_valid[wr,wc]
            same_r, same_c, target = wr[paired_train], wc[paired_train], A[paired_train]
            for key, features, mask in (("summer", basic, valid), ("winter", winter_base, winter_valid)):
                fitted = fit_model("rf", features[same_r,same_c], target, cfg["seed"])
                _, seasonal, _ = predict(fitted, features, mask, study, cfg["certainty"])
                write_tif(out/f"A_paired_{key}_2021_class.tif", seasonal, grid, 255)
                sensitivity[key] = seasonal
            status["seasonal"] = dict(paired_weak_points=int(paired_train.sum()),
                                      winter_scene=meta_w["product_id"],
                                      winter_scene_cloud=meta_w["scene_cloud"])
    changes, tables = {}, []
    for name in sorted(quality_by_year[1992].keys() & quality_by_year[2021].keys()):
        values = change_codes(quality_by_year[1992][name], quality_by_year[2021][name])
        changes[name] = values
        write_tif(out/f"{name}_change.tif", values, grid, 255)
        tables.extend(summarize_change(values, units, name))
    vector_classes(out/"A_rf_spectral_change.shp", changes["A_rf_spectral"], grid, district)
    baseline_gain = changes["A_rf_spectral"] == 2
    candidates = np.where(study, 0, 255).astype("uint8")
    candidates[baseline_gain] = np.where(changes["E_agreement"][baseline_gain] == 2, 1, 2)
    write_tif(out/"gain_review.tif", candidates, grid, 255,
              ("1=agreed_gain;2=baseline_gain_to_review;0=other;255=outside",))
    first = quality_by_year[1992]["A_rf_spectral"]
    summer = change_codes(first, sensitivity["summer"])
    winter = change_codes(first, sensitivity["winter"])
    both = np.isin(summer,(1,2,3,4)) & np.isin(winter,(1,2,3,4))
    flip = np.where(both, np.where((summer == 2) != (winter == 2), 2, 1),
                    np.where(study, 0, 255)).astype("uint8")
    write_tif(out/"season_gain_flip.tif", flip, grid, 255)
    sensitivity_rows = []
    for unit_id, name, ids, weights in units:
        use = both.flat[ids]
        summer_gain = use & (summer.flat[ids] == 2)
        winter_gain = use & (winter.flat[ids] == 2)
        sensitivity_rows.append(dict(unit_id=unit_id, name=name, joint_classifiable_pct=100*weights[use].sum()/weights.sum(),
                                     summer_gain_km2=weights[summer_gain].sum()/1e6,
                                     winter_gain_km2=weights[winter_gain].sum()/1e6,
                                     gain_flip_km2=weights[summer_gain ^ winter_gain].sum()/1e6))
    unit_tables = pd.DataFrame(tables)
    unit_tables.to_csv(out/"township_change.csv", index=False, encoding="utf-8-sig")
    gain_review_areas(unit_tables).to_csv(out/"gain_review_by_unit.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame(sensitivity_rows).to_csv(out/"season_sensitivity.csv", index=False, encoding="utf-8-sig")
    pd.concat(development_points, ignore_index=True).to_csv(out/"weak_oof_predictions.csv", index=False)
    pd.DataFrame(development_metrics).to_csv(out/"weak_oof_metrics.csv", index=False)
    validate_labels(out, clcd_by_year, hard_by_year, reviews, difficult, "block_classification_scores.csv")
    validate_labels(out, clcd_by_year, quality_by_year, reviews, difficult, "block_published_map_scores.csv")
    change_checks(out, design, reviews, changes)
    export_training_queue(review_file, split, out)
    report = dict(evidence="preliminary_weak_labels", experiments=status, certainty=cfg["certainty"],
                  context_models=CONTEXT_MODELS, training_seed=cfg["seed"],
                  feature_names={method: list(CONTEXT_FEATURES if method in CONTEXT_MODELS else BASE_FEATURES)
                                 for method in sorted(hard_by_year[1992].keys() | hard_by_year[2021].keys())},
                  agreement_members=list(AGREEMENT_MEMBERS),
                  independent_accuracy="partial_reference" if any(len(r) for r in reviews.values()) else "pending_manual",
                  area_inference="mapped_area_only", model_selection="none",
                  preparation_sha256=sha(batch/"preparation.json"))
    json_out(out/"run.json", report)
    return report
