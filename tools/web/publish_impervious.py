"""将指定二分类实验作为独立子批次，挂到本机成果清单。"""

import argparse
import json
from itertools import combinations
from pathlib import Path
import shutil

import numpy as np
import pandas as pd
import rasterio
from PIL import Image

from rs_urban.impervious.models import agreement_map, scores


def paired_results(output, members):
    """在两个模型都给出确定预测的同一批折外点上，分别统计误报与漏报。"""
    oof = pd.read_csv(output / "weak_oof_predictions.csv")
    result = []
    for year, points in oof.groupby("year"):
        for decision in ("hard", "published"):
            decisions = points.pivot(index=["point_id", "fold", "label"], columns="method", values=decision)
            if decisions.isna().any().any():
                raise ValueError(f"{year} 折外点、分折或标签未对齐")
            truth = decisions.index.get_level_values("label")
            # 一致性方案只在允许拒判时有定义，须用同一折外点的三个预测重建。
            if decision == "published":
                decisions["E_agreement"] = agreement_map([decisions[key].to_numpy() for key in members])
            for left, right in combinations(decisions.columns, 2):
                chosen = decisions[left].isin([1, 2]) & decisions[right].isin([1, 2])
                models = {key: scores(truth.to_numpy()[chosen], decisions.loc[chosen, key].to_numpy())
                          for key in (left, right)}
                result.append(dict(year=int(year), decision=decision, models=models,
                                   n=int(chosen.sum()), disagree=int((chosen & decisions[left].ne(decisions[right])).sum())))
    return result


def export_experiment(output, api, release_id):
    run = json.loads((output / "run.json").read_text(encoding="utf8"))
    if not run.get("agreement_members"):
        raise ValueError("该实验没有三模型一致性成果")
    relative = Path("experiments") / output.name
    dest = api / relative
    dest.mkdir(parents=True, exist_ok=True)

    def table(name):
        return pd.read_csv(output / name, dtype={"unit_id": str})

    # 仅导出汇总和分类图；带坐标的盲审／训练点留在研究用目录。
    metrics = table("weak_oof_metrics.csv")
    district = table("township_change.csv").query("unit_id == '510114'")
    files = ["weak_oof_metrics.csv", "block_published_map_scores.csv", "block_gain_scores.csv",
             "township_change.csv", "season_sensitivity.csv", "gain_review_by_unit.csv", "gain_review.tif",
             "E_agreement_change.tif", "E_agreement_1992_class.tif", "E_agreement_2021_class.tif"]
    # 地图、可选方法和评价表均来自同一实验。只发布真正产出的方案。
    maps, hard_maps = {}, {}
    palette = np.zeros((256, 4), dtype=np.uint8)
    palette[1:4] = [[24, 100, 102, 255], [224, 231, 218, 255], [224, 158, 58, 255]]
    for row in metrics.query("decision == 'published'").itertuples():
        method, year = row.method, int(row.year)
        stem = f"{method}_{year}"
        raster = f"{stem}_class.tif"
        if raster not in files:
            files.append(raster)
        with rasterio.open(output/raster) as ds:
            labels = ds.read(1)
        image = f"agreement-{year}.png" if method == "E_agreement" else f"{stem}.png"
        Image.fromarray(palette[labels]).save(dest/image)
        maps.setdefault(method, {})[year] = (relative/image).as_posix()
        if method != "E_agreement":
            with rasterio.open(output/f"{stem}_score.tif") as ds:
                score = ds.read(1)
            # 与推断代码使用同一阈值，缺测与区外沿用原图编码。
            hard = np.where(np.isin(labels, [1, 2, 3]), np.where(score >= .5, 1, 2), labels)
            image = f"{stem}-hard.png"
            Image.fromarray(palette[hard]).save(dest/image)
            hard_maps.setdefault(method, {})[year] = (relative/image).as_posix()
    for method in district.experiment:
        change = f"{method}_change.tif"
        if change not in files:
            files.append(change)
    for name in files:
        shutil.copyfile(output/name, dest/name)
    pairs = paired_results(output, run["agreement_members"])
    pair_file = "common_point_comparison.csv"
    rows = []
    for pair in pairs:
        left, right = pair["models"]
        row = {key: pair[key] for key in ("year", "decision", "n", "disagree")}
        for prefix, method in (("a", left), ("b", right)):
            row[prefix] = method
            for key in ("tp", "fp", "fn", "tn", "precision", "recall", "f1"):
                row[f"{prefix}_{key}"] = pair["models"][method][key]
        rows.append(row)
    pd.DataFrame(rows).to_csv(dest/pair_file, index=False, encoding="utf-8-sig")
    files.append(pair_file)
    summary = dict(experiment=output.name, independent_accuracy=run["independent_accuracy"],
                   feature_names=run.get("feature_names", {}), agreement_members=run["agreement_members"],
                   certainty=run["certainty"], years=run["experiments"],
                   metrics=json.loads(metrics.to_json(orient="records")),
                   area=json.loads(district.to_json(orient="records")), previews=maps["E_agreement"],
                   maps=maps, hard_maps=hard_maps, pairs=pairs,
                   review_areas=json.loads(table("gain_review_by_unit.csv").to_json(orient="records")),
                   downloads={name:(relative/name).as_posix() for name in files})
    index = relative/"summary.json"
    (api/index).write_text(json.dumps(dict(run_id=release_id, data=summary), ensure_ascii=False),
                           encoding="utf8")
    return {"status": "ready", "reason": None, "path": index.as_posix()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("experiment", type=Path)
    parser.add_argument("--api", type=Path,
                        default=Path(__file__).resolve().parents[2]/"web/public/api/v1")
    args = parser.parse_args()
    manifest_path = args.api/"manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf8"))
    manifest["resources"]["impervious"] = export_experiment(args.experiment, args.api, manifest["run_id"])
    temporary = manifest_path.with_suffix(".tmp")
    temporary.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf8")
    temporary.replace(manifest_path)
