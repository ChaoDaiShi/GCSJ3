"""将指定二分类实验作为独立子批次，挂到本机成果清单。"""

import argparse
import json
from pathlib import Path
import shutil

import numpy as np
import pandas as pd
import rasterio
from PIL import Image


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
    for name in files:
        shutil.copyfile(output/name, dest/name)
    palette = np.zeros((256, 4), dtype=np.uint8)
    palette[1:4] = [[24, 100, 102, 255], [224, 231, 218, 255], [224, 158, 58, 255]]
    previews = {}
    for year in [1992, 2021]:
        image = f"agreement-{year}.png"
        with rasterio.open(output/f"E_agreement_{year}_class.tif") as ds:
            Image.fromarray(palette[ds.read(1)]).save(dest/image)
        previews[year] = (relative/image).as_posix()
    summary = dict(experiment=output.name, independent_accuracy=run["independent_accuracy"],
                   certainty=run["certainty"], years=run["experiments"],
                   metrics=json.loads(metrics.to_json(orient="records")),
                   area=json.loads(district.to_json(orient="records")), previews=previews,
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
