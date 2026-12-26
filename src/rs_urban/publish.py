"""Publish verified BCD outputs as files consumed by the Vue application."""

from __future__ import annotations

import hashlib
import json
from csv import DictReader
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
from rs_urban.web_analysis import create_snapshot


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


def _method_result(ctx, source, slot, staging, run_id, driver_inputs):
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
    options = summary.get("driver_options")
    grid_hash = summary["web_tables"].get("driver_grid.csv")
    if options and options["factors"] and grid_hash:
        grid_path = root / "driver_grid.csv"
        if digest(grid_path) != grid_hash:
            raise ValueError(f"Driver grid changed for {source}. Re-run analysis before publishing.")
        numeric = ["ueii", *options["factors"]]
        with grid_path.open(encoding="utf-8", newline="") as stream:
            grid = pd.DataFrame(
                {"grid_id": row["grid_id"], **{name: float(row[name] or "nan") for name in numeric}}
                for row in DictReader(stream)
            )
        driver_inputs[slot] = (grid, options["factors"], options)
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


def publish_comparison(ctx, destination: Path, sources, data_origin="observed", database=None):
    if len(set(sources)) != 2 or any(source not in MODEL_NAMES for source in sources):
        raise ValueError("Select two distinct BCD classification sources.")
    return _publish(ctx, destination, database, data_origin, "bcd-comparison",
                    lambda stage, run_id, inputs: [
                        _method_result(ctx, source, slot, stage, run_id, inputs)
                        for source, slot in zip(sources, ["baseline", "optimized"])
                    ])


def publish_archive(ctx, destination: Path, database=None, *, atlas_builder=None):
    """Import available historical evaluation reports with their original scope."""
    config = ctx.config
    classes = config["classes"]
    codes = [item["code"] for item in classes]
    scores = []
    for year in config["years"]:
        path = ctx.reports / "accuracy" / f"evaluation_{year}.json"
        report = _read_json(path)
        matrix = report["matrix_final"]
        total = sum(map(sum, matrix))
        if (report["year"] != year or total != report["total_samples"] or total <= 0
                or len(matrix) != len(codes) or any(len(row) != len(codes) for row in matrix)
                or [row["class_id"] for row in report["metrics_final"]] != codes
                or not np.isclose(np.trace(matrix) / total, report["oa_final"])):
            raise ValueError(f"Historical evaluation is inconsistent: {path.name}")
        expected = sum(sum(row) * sum(matrix[k][i] for k in range(len(codes)))
                       for i, row in enumerate(matrix)) / total**2
        scores.append({
            "year": year, "holdout_sha256": None, "oa": report["oa_final"],
            "kappa": (report["oa_final"] - expected) / (1 - expected) if expected < 1 else None,
            "built_up_f1": report["built_up_f1_final"], "confusion": matrix,
            "confusion_columns": codes, "n": total, "report_sha256": digest(path),
        })
    statistics_path = ctx.reports / "analysis" / "statistics.json"
    statistics = _read_json(statistics_path)
    district = statistics["district_summary"]
    towns = statistics["townships_summary"]
    if (statistics["boundary_year"] != config["boundary_reference_year"]
            or statistics["elapsed_years"] != config["years"][-1] - config["years"][0]
            or len({row["unit_id"] for row in towns}) != config["expected_township_count"]
            or any(not np.isclose(sum(row[key] for row in towns), district[key], rtol=0, atol=0.00001)
                   for key in ["added_km2", "lost_km2", "net_km2"])):
        raise ValueError(f"Historical expansion is inconsistent: {statistics_path.name}")
    method = {
        "id": "baseline", "model_name": "历史随机森林 RF", "source": "archive",
        "classes": classes, "years": config["years"], "class_schema": None,
        "boundary_sha256": None, "grid_sha256": None, "comparison_mask_sha256": None,
        "accuracy": scores, "maps": [], "drivers": [],
        "expansion": {"elapsed_years": statistics["elapsed_years"], "district": district,
                      "townships": towns, "report_sha256": digest(statistics_path)},
    }
    return _publish(ctx, destination, database, "observed", "accuracy-archive",
                    lambda _stage, _run, _inputs: [method], atlas_builder=atlas_builder)


def _publish(ctx, destination, database, data_origin, profile, build_methods, *, atlas_builder=None):
    database = database or ctx.root / ".cache/web-analysis"
    database.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc)
    run_id = now.strftime("%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
    runs = destination / "runs"
    runs.mkdir(parents=True, exist_ok=True)
    resources = {}
    config = ctx.config
    manifest = {
        "contract_version": "1", "profile": profile,
        "project_id": config["project_slug"], "project_name": config["study_area"],
        "years": config["years"], "boundary_year": config["boundary_reference_year"],
        "expected_township_count": config["expected_township_count"],
        "release_state": "published", "run_id": run_id, "published_at": now.isoformat(), "analysis_version": 2,
        "data_origin": data_origin, "resources": resources,
    }
    with TemporaryDirectory(prefix=".publish-", dir=destination) as tmp, \
            TemporaryDirectory(prefix=".publish-", dir=database) as db_tmp:
        stage = Path(tmp) / "results"
        stage.mkdir()
        inputs = {}
        methods = build_methods(stage, run_id, inputs)
        db_stage = Path(db_tmp) / "analysis.sqlite"
        create_snapshot(db_stage, methods, inputs)
        payloads = {"method_comparison": {"methods": methods}}
        if atlas_builder is not None:
            spectrum = Path(db_tmp) / "spectra.npy"
            payloads["atlas"] = atlas_builder(stage, spectrum)
        if methods[0]["expansion"] is not None:
            payloads["expansion"] = methods[0]["expansion"]
        for name, data in payloads.items():
            write_json(stage / f"{name}.json", {"run_id": run_id, "data": data})
            resources[name] = {"status": "ready", "path": f"runs/{run_id}/{name}.json", "reason": None}
        manifest_path = Path(tmp) / "manifest.json"
        write_json(manifest_path, manifest)
        stage.rename(runs / run_id)
        db_stage.replace(database / f"{run_id}.sqlite")
        if atlas_builder is not None:
            spectrum.replace(database / f"{run_id}.npy")
        manifest_path.replace(destination / "manifest.json")
    return run_id
