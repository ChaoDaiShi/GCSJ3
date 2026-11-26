"""Publish verified BCD outputs as files consumed by the Vue application."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import numpy as np
import pandas as pd
import rasterio
from PIL import Image

from rs_urban.enhance import digest, write_json
from rs_urban.spatial import grid_fingerprint, source_maps


MODEL_NAMES = {
    "rf": "随机森林 RF",
    "svm": "径向基核 SVM",
    "stacking": "Stacking 集成",
    "stacking_obia": "Stacking + SLIC 对象平滑",
    "stacking_crf": "Stacking + DenseCRF",
    "stacking_obia_crf": "Stacking + SLIC + DenseCRF",
}


def _read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _method_result(ctx, source, slot, staging, run_id):
    config = ctx.config
    years, classes = config["years"], config["classes"]
    schema = [(item["code"], item["name"]) for item in classes]
    class_schema = hashlib.sha256(json.dumps(schema, ensure_ascii=False).encode()).hexdigest()
    legend = [{"name": item["name"], "color": item["color"]} for item in classes]
    boundary = ctx.data / "processed" / "boundaries" / "xindu_2021.gpkg"
    boundary_sha = digest(boundary)
    root = ctx.outputs / "bcd" / "analysis" / source
    summary = _read_json(root / "summary.json")
    maps = source_maps(ctx, source)
    map_hashes = [digest(path) for path in maps]
    if (summary["source"] != source or summary["years"] != years
            or [item["sha256"] for item in summary["inputs"]] != [*map_hashes, boundary_sha]
            or not summary["area_balance"]["is_balanced"]):
        raise ValueError(f"Analysis inputs changed for {source}. Re-run the analysis before publishing.")

    names = ["district.csv", "township.csv", "geodetector.json"]
    if any(digest(root / name) != summary.get("web_tables", {}).get(name) for name in names):
        raise ValueError(f"Web tables changed for {source}. Re-run the analysis before publishing.")
    district, towns = [
        json.loads(pd.read_csv(root / name, dtype={"unit_id": str}).to_json(orient="records", force_ascii=False))
        for name in names[:2]
    ]
    detector = _read_json(root / names[2])
    accuracy, images = [], []
    for year, path, sha in zip(years, maps, map_hashes):
        score = _read_json(ctx.reports / "bcd" / f"accuracy_{year}_{source}.json")
        holdout = ctx.data / "processed" / "samples" / str(year) / "holdout.csv"
        if (score["map_sha256"] != sha or score["holdout_sha256"] != digest(holdout)
                or score["year"] != year or score["method"] != source
                or score.get("classes") != classes):
            raise ValueError(f"Classification or evaluation inputs changed for {source} {year}. Re-run classification.")
        accuracy.append({key: score[key] for key in [
            "year", "holdout_sha256", "oa", "kappa", "confusion", "confusion_columns", "coverage", "n", "feature_names",
        ]} | {"built_up_f1": score["f1"]["1"]})
        image_name = f"{slot}-{year}.png"
        with rasterio.open(path) as raster:
            if grid_fingerprint(raster) != summary["grid_sha256"]:
                raise ValueError(f"Analysis grid changed for {source} {year}. Re-run analysis.")
            values = raster.read(1, masked=True).filled(0)
        rgba = np.zeros((256, 4), dtype=np.uint8)
        for item in classes:
            rgba[item["code"]] = (*bytes.fromhex(item["color"].lstrip("#")), 255)
        Image.fromarray(rgba[values]).save(staging / image_name, optimize=True)
        images.append({"year": year, "path": f"runs/{run_id}/{image_name}", "legend": legend})

    return {
        "id": slot, "model_name": MODEL_NAMES[source], "source": source,
        "class_schema": class_schema, "classes": classes, "years": years,
        "boundary_sha256": boundary_sha, "grid_sha256": summary["grid_sha256"],
        "comparison_mask_sha256": summary["comparison_mask_sha256"],
        "accuracy": accuracy, "maps": images,
        "expansion": {"elapsed_years": years[-1] - years[0], "district": district[0], "townships": towns},
        "drivers": [{"name": row["factor"], "q": row["q"], "p_value": row["p_permutation"]}
                    for row in detector.get("factors", [])],
    }


def publish_comparison(ctx, destination: Path, sources, data_origin="observed"):
    if len(set(sources)) != 2 or any(source not in MODEL_NAMES for source in sources):
        raise ValueError("Select two distinct BCD classification sources.")
    now = datetime.now(timezone.utc)
    run_id = now.strftime("%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    runs = destination / "runs"
    runs.mkdir(parents=True, exist_ok=True)
    resources = {}
    config = ctx.config
    manifest = {
        "contract_version": "1", "profile": "bcd-comparison",
        "project_id": config["project_slug"], "project_name": config["study_area"],
        "years": config["years"], "boundary_year": config["boundary_reference_year"],
        "expected_township_count": config["expected_township_count"],
        "release_state": "published", "run_id": run_id, "published_at": now.isoformat(),
        "data_origin": data_origin, "resources": resources,
    }
    with TemporaryDirectory(prefix=".publish-", dir=destination) as tmp:
        stage = Path(tmp) / "results"
        stage.mkdir()
        methods = [_method_result(ctx, source, slot, stage, run_id)
                   for source, slot in zip(sources, ["baseline", "optimized"])]
        payloads = {"method_comparison": {"methods": methods}, "expansion": methods[0]["expansion"]}
        for name, data in payloads.items():
            write_json(stage / f"{name}.json", {"run_id": run_id, "data": data})
            resources[name] = {"status": "ready", "path": f"runs/{run_id}/{name}.json", "reason": None}
        manifest_path = Path(tmp) / "manifest.json"
        write_json(manifest_path, manifest)
        stage.rename(runs / run_id)
        manifest_path.replace(destination / "manifest.json")
    return run_id
