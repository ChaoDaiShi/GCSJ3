"""从实景批次的已拟合模型和留出表生成四类分类对照。"""

import argparse
import csv
import hashlib
import json
from itertools import combinations
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from PIL import Image
import rasterio

from rs_urban.classify import SINGLE_MODELS, fit_single_model
from rs_urban.impervious.inputs import grid_from_aoi
from rs_urban.impervious.workflow import area_units
from rs_urban.optimized_classification.contracts import FEATURE_NAMES, GridKey
from rs_urban.optimized_classification.evaluation import (
    compute_class_metrics, compute_confusion_matrix, compute_holdout_id, compute_kappa, compute_oa,
)

OBJECT_IDS = {f"object_{algorithm}" for algorithm in SINGLE_MODELS}
CLASS_NAMES = ("建设用地", "耕地", "林草植被", "水体")


def paired_changes(truth, predictions):
    """区分一侧纠正和两侧都错但预测地类不同的情况。"""
    rows = []
    for left, right in combinations(predictions, 2):
        a, b = predictions[left], predictions[right]
        disagreement = a != b
        rows.append(dict(disagree=int(disagreement.sum()), only_correct={
            left: int(np.sum(disagreement & (a == truth))),
            right: int(np.sum(disagreement & (b == truth))),
        }))
    return rows


def group_accuracy(correct, group_ids):
    """按地块组计算正确率。只发布各组计数供前端复算，不导出测试点或地块编号。"""
    counts = pd.Series(correct).groupby(group_ids).agg(["sum", "size"])
    groups = [{"correct": int(hits), "total": int(total)} for hits, total in counts.itertuples(index=False)]
    return float((counts["sum"] / counts["size"]).mean()), groups


def object_map(ids, prediction, segments, classes):
    """基学习器输出 Stacking 内部编码，先还原地类代码，再按对象 ID 对齐。"""
    lookup = pd.Series(classes[np.asarray(prediction).reshape(-1).astype(int)], index=ids)
    valid = segments > 0
    result = np.zeros(segments.shape, dtype="uint8")
    result[valid] = lookup.loc[segments[valid]].to_numpy()
    return result


def train_object_models(run, out):
    """只在冻结训练表拟合。训练阶段以留出掩膜核对对象隔离，不读留出类别。"""
    train = pd.read_csv(run/"train_objects.csv")
    objects = pd.read_csv(run/"object_features.csv")
    with rasterio.open(run/"segments.tif") as ds:
        segments, profile = ds.read(1), ds.profile.copy()
    with rasterio.open(run/"samples/holdout_mask.tif") as ds:
        reserved = np.unique(segments[ds.read(1) == 1])
    if train.segment_id.isin(reserved).any():
        raise ValueError(f"{run} 有训练对象覆盖留出点")
    out.mkdir(parents=True, exist_ok=False)
    features = list(FEATURE_NAMES)
    profile.update(dtype="uint8", nodata=0, compress="deflate")
    labels = train.class_id.to_numpy()
    for algorithm in SINGLE_MODELS:
        model = fit_single_model(algorithm, train[features], labels, seed=42)
        # argmax 得到概率列下标。object_map 先用 classes_ 恢复地类，再按对象编号回填。
        encoded = model.predict_proba(objects[features]).argmax(axis=1)
        image = object_map(objects.segment_id, encoded, segments, model.classes_)
        with rasterio.open(out/f"object_{algorithm}.tif", "w", **profile) as dst:
            dst.write(image, 1)
        joblib.dump(model, out/f"object_{algorithm}.joblib")
    metadata = dict(feature_names=features, models=list(SINGLE_MODELS), seed=42,
                    train_objects=len(train), train_groups=int(train.group_id.nunique()),
                    train_sha256=hashlib.sha256((run/"train_objects.csv").read_bytes()).hexdigest())
    (out/"inputs.json").write_text(json.dumps(metadata, indent=2), encoding="utf8")
    print(run, len(train), "training objects", features, flush=True)


def grid_predictions(run, year, resolution, independent=None):
    """按已保存模型推断整景对象，不重新拟合或改变留出划分。"""
    with rasterio.open(run/"segments.tif") as ds:
        segments = ds.read(1)
        grid = ds.shape, ds.transform, ds.crs

    def read(path, all_bands=False):
        with rasterio.open(path) as src:
            if (src.shape, src.transform, src.crs) != grid:
                raise ValueError(f"模型与对象网格未对齐：{path}")
            return src.read() if all_bands else src.read(1)

    if independent:
        metadata = json.loads((independent/"inputs.json").read_text(encoding="utf8"))
        if metadata["train_sha256"] != hashlib.sha256((run/"train_objects.csv").read_bytes()).hexdigest():
            raise ValueError("独立分类器和集成模型使用的对象训练集不同")
        if metadata["feature_names"] != list(FEATURE_NAMES):
            raise ValueError("独立分类器与对象特征表的字段顺序不同")
        for algorithm in metadata["models"]:
            name = f"object_{algorithm}"
            yield name, read(independent/f"{name}.tif"), metadata["feature_names"]
    if resolution == 30:
        for name in ("svm_6band", "rf_indices"):
            fields = json.loads((run/f"baselines/{name}.json").read_text(encoding="utf8"))["feature_names"]
            yield name, read(run/f"baselines/{name}.tif"), fields

    objects = pd.read_csv(run/"object_features.csv")
    fitted = joblib.load(run/"stacking/model.joblib")
    x = objects[list(fitted.feature_names_in_)]
    # 直接读取在全部训练对象上拟合的三个基模型，单独制图时跳过第二层逻辑回归。
    for name, estimator in fitted.named_estimators_.items():
        prediction = estimator.predict(x)
        yield f"object_{name}", object_map(objects.segment_id, prediction, segments, fitted.classes_), list(x.columns)

    probability = read(run/"stacking/probabilities.tif", all_bands=True)
    # 四个波段固定对应类别 1 至 4。沿波段轴找最大概率，保留 0 表示无数据。
    before = np.where(np.all(probability >= 0, axis=0), probability.argmax(axis=0) + 1, 0)
    yield "stacking_before_crf", before.astype("uint8"), list(x.columns)
    yield "obia_stacking", read(run/f"final/lulc_{year}_{resolution}m.tif"), list(x.columns)


def export_grid(public_api, batch_dir, outputs, reports, reference, palette, standalone_run=None):
    """每个模型共用同一批留出像元，缺测不能静默改变精度分母。"""
    year, resolution = reference["year"], reference["resolution"]
    sub = Path(str(year)) / f"{resolution}m"
    samples = pd.read_csv(reports/sub/"holdout/holdout_pixels.csv")
    # 1992 年历史评价以 v1 写入指纹；两个 2021 年网格使用采样记录中的版本。
    version = json.loads((reports/sub/"sampling.json").read_text(encoding="utf8"))["sample_version"]
    holdout_id = compute_holdout_id(GridKey(year, resolution), "v1" if year == 1992 else version,
                                    samples.to_dict("records"))
    if holdout_id != reference["holdout_sha256"]:
        raise ValueError(f"{sub} 的留出点与发布批次不一致")
    truth = samples.class_id.to_numpy()
    results = []
    rasters = {}
    predictions = {}
    independent = standalone_run/sub if standalone_run else None
    for method, image, fields in grid_predictions(outputs/sub, year, resolution, independent):
        if resolution == 30:
            rasters[method] = image
        predicted = image[samples.row.to_numpy(), samples.col.to_numpy()]
        predictions[method] = predicted
        matrix = compute_confusion_matrix(truth, predicted)
        if np.sum(matrix) != len(samples):
            raise ValueError(f"{sub}/{method} 存在无有效预测的留出点")
        oa = compute_oa(matrix)
        metrics = compute_class_metrics(matrix)
        equal_oa, groups = group_accuracy(truth == predicted, samples.group_id)
        previous = reference["model_metrics"].get(method)
        if previous and (not np.isclose(previous["oa"], oa) or
                         not np.allclose(previous["f1"], [m["f1"] for m in metrics])):
            raise ValueError(f"{sub}/{method} 复算与原评价不一致")
        path = f"{batch_dir}/maps/{method}-{year}-{resolution}m.png"
        (public_api/path).parent.mkdir(parents=True, exist_ok=True)
        Image.fromarray(palette[image]).save(public_api/path)
        extra = {}
        if method in ("stacking_before_crf", "obia_stacking"):
            stacking = json.loads((outputs/sub/"stacking/model.json").read_text(encoding="utf8"))
            extra["meta_features"] = [f"{alg}_p{code}" for alg in ("rf", "lightgbm", "catboost")
                                      for code in stacking["class_order"]]
            if method == "obia_stacking":
                post = json.loads((outputs/sub/"final/postprocess.json").read_text(encoding="utf8"))
                extra["crf_bands"] = post["parameters"]["bilateral_bands"]
        if resolution == 30 or method in OBJECT_IDS:
            raster = f"{batch_dir}/files/{method}-{year}-{resolution}m.tif"
            target = public_api/raster
            target.parent.mkdir(parents=True, exist_ok=True)
            if method in OBJECT_IDS:
                target.write_bytes((independent/f"{method}.tif").read_bytes())
            else:
                # 导出与留出评价逐格相同的整景预测，保留原投影和 0 缺测编码。
                with rasterio.open(outputs/sub/"segments.tif") as source:
                    profile = source.profile.copy()
                profile.update(dtype="uint8", count=1, nodata=0, compress="deflate")
                with rasterio.open(target, "w", **profile) as dst:
                    dst.write(image, 1)
            extra["raster_path"] = raster
        results.append(dict(
            feature_names=fields, **extra,
            year=year, resolution_m=resolution, model_id=method, holdout_id=holdout_id,
            sample_count=len(samples), group_count=int(samples.group_id.nunique()),
            oa=oa, kappa=compute_kappa(matrix), confusion_matrix=matrix, class_metrics=metrics,
            macro_f1=float(np.mean([m["f1"] for m in metrics])) if all(m["support"] for m in metrics) else None,
            map_path=path, group_equal_oa=equal_oa, group_counts=groups,
        ))
    return results, paired_changes(truth, predictions), rasters


def transition_rows(first, last, units):
    """按 1992 行、2021 列统计，各单元边缘按真实交面积计权。缺测退出分母。"""
    rows = []
    for unit_id, name, indices, weights in units:
        a, b = first.flat[indices], last.flat[indices]
        joint = np.isin(a, (1, 2, 3, 4)) & np.isin(b, (1, 2, 3, 4))
        codes = 4 * (a[joint] - 1) + (b[joint] - 1)
        matrix = np.bincount(codes, weights[joint], minlength=16).reshape(4, 4) / 1e6
        added, lost = matrix[1:, 0].sum(), matrix[0, 1:].sum()
        rows.append(dict(unit_id=unit_id, name=name, matrix_km2=matrix.tolist(),
                         comparable_area_km2=matrix.sum(), coverage_pct=100 * matrix.sum() / (weights.sum() / 1e6),
                         added_km2=added,
                         lost_km2=lost, net_km2=added - lost))
    return rows


def write_transitions(path, method, rows):
    """每个统计单元按 1992 地类写四行。保留面积不计入转入和转出，单位为平方千米。"""
    with path.open("w", newline="", encoding="utf-8-sig") as file:
        table = csv.writer(file)
        table.writerow(["模型", "行政区代码", "统计单元", "共同有效面积_km2", "有效覆盖率_pct", "1992年地类",
                        *(f"2021年{label}_km2" for label in CLASS_NAMES),
                        "保留_km2", "转入_km2", "转出_km2", "净转入_km2"])
        for row in rows:
            matrix = np.asarray(row["matrix_km2"])
            for i, name in enumerate(CLASS_NAMES):
                stable = matrix[i, i]
                incoming = matrix[:, i].sum() - stable
                outgoing = matrix[i].sum() - stable
                table.writerow([method, row["unit_id"], row["name"], row["comparable_area_km2"],
                                row["coverage_pct"], name, *matrix[i], stable, incoming, outgoing, incoming - outgoing])


def export_accuracy(public_api, batch_dir, outputs, reports, evaluation, paired, palette, standalone_run=None):
    accuracy = {**evaluation[0], "evaluations": [], "pairs": {}}
    maps = {}
    for reference, grid in zip(paired, evaluation, strict=True):
        rows, changes, rasters = export_grid(public_api, batch_dir, outputs, reports, reference, palette, standalone_run)
        if rasters:
            maps[reference["year"]] = rasters
        accuracy["pairs"][f"{reference['year']}/{reference['resolution']}"] = changes
        saved = {row["model_id"]: row for row in grid["evaluations"]}
        for row in rows:
            previous = saved.get(row["model_id"])
            if previous:
                if any(previous[key] != row[key] for key in
                       ("year", "resolution_m", "holdout_id", "confusion_matrix")):
                    raise ValueError(f"留出评价与已存矩阵不一致：{row['model_id']}")
                row.update(previous)
            else:
                row.update(meets_minimum=None, meets_target=None)
        accuracy["evaluations"].extend(rows)
    data = Path(__file__).resolve().parents[2]/"data"
    grid, study = grid_from_aoi(data/"processed/grids/aoi_30m.tif")
    _, units = area_units(data, grid, study)
    accuracy["change_by_model"] = {
        method: transition_rows(first, maps[2021][method], units)
        for method, first in maps[1992].items() if method in maps[2021]
    }
    (public_api/batch_dir/"files").mkdir(parents=True, exist_ok=True)
    accuracy["transition_csv_by_model"] = {}
    for method, rows in accuracy["change_by_model"].items():
        path = f"{batch_dir}/files/{method}-transitions-30m.csv"
        write_transitions(public_api/path, method, rows)
        accuracy["transition_csv_by_model"][method] = path
    path = f"{batch_dir}/files/classifier-metrics.csv"
    with (public_api/path).open("w", newline="", encoding="utf-8-sig") as file:
        fields = ("year", "resolution_m", "model_id", "holdout_id", "sample_count",
                  "group_count", "oa", "group_equal_oa", "kappa", "macro_f1")
        csv_out = csv.writer(file)
        csv_out.writerow([*fields, "input_count", "feature_names", "class_id", "precision", "recall", "f1", "support"])
        for row in accuracy["evaluations"]:
            for metric in row["class_metrics"]:
                csv_out.writerow([*(row[key] for key in fields), len(row["feature_names"]), "|".join(row["feature_names"]),
                                  *(metric[key] for key in
                                  ("class_id", "precision", "recall", "f1", "support"))])
    accuracy["metrics_csv"] = path
    return accuracy, maps, units


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="在原四类对象训练集上拟合 MLP、KNN、逻辑回归和 ExtraTrees")
    parser.add_argument("--objects", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    for grid_dir in ("1992/30m", "2021/30m", "2021/15m"):
        train_object_models(args.objects/grid_dir, args.out/grid_dir)
