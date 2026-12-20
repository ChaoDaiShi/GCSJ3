"""SQLite snapshots and interactive queries for published research batches."""

from __future__ import annotations

import json
import math
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path
from statistics import correlation, linear_regression

import pandas as pd

from rs_urban.accuracy_review import store_accuracy
from rs_urban.detector import detect


METRICS = ("net_km2", "added_km2", "lost_km2", "annual_intensity_pct")
ASSOCIATION_FACTORS = ("total_area_km2", "built_1992_km2", "valid_ratio")


def create_snapshot(path: Path, methods, inputs):
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript("""
            CREATE TABLE methods (id TEXT PRIMARY KEY, model TEXT, expansion TEXT);
            CREATE TABLE driver_settings (method TEXT PRIMARY KEY, factors TEXT,
                bins INTEGER, permutations INTEGER, seed INTEGER);
            CREATE TABLE driver_grid (method TEXT, grid_id TEXT, ueii REAL, factors TEXT,
                PRIMARY KEY (method, grid_id));
        """)
        db.executemany("INSERT INTO methods VALUES (?, ?, ?)", [
            (method["id"], method["model_name"], json.dumps(method["expansion"], allow_nan=False))
            for method in methods
        ])
        for method, (table, factors, options) in inputs.items():
            db.execute("INSERT INTO driver_settings VALUES (?, ?, ?, ?, ?)", (
                method, json.dumps(factors), options["factor_bins"],
                options["permutations"], options["seed"],
            ))
            db.executemany("INSERT INTO driver_grid VALUES (?, ?, ?, ?)", (
                (method, grid_id, _finite(ueii), json.dumps(dict(zip(factors, map(_finite, values)))))
                for grid_id, ueii, *values in table[["grid_id", "ueii", *factors]].itertuples(index=False, name=None)
            ))
        store_accuracy(db, methods)


def _finite(value):
    return float(value) if math.isfinite(value) else None


@contextmanager
def open_snapshot(directory: Path, run_id: str):
    path = (directory / f"{run_id}.sqlite").resolve()
    with closing(sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)) as db:
        yield db


def options(db):
    settings = dict(db.execute("SELECT method, factors FROM driver_settings"))
    units = {}
    methods = []
    for method, label, raw in db.execute("SELECT id, model, expansion FROM methods"):
        expansion = json.loads(raw)
        towns = expansion["townships"] if expansion else []
        methods.append({"id": method, "label": label, "factors": json.loads(settings.get(method, "[]")),
                        "has_expansion": expansion is not None, "association_factors": _association_factors(towns)})
        if expansion:
            units.update({row["unit_id"]: row["name"] for row in expansion["townships"]})
    return {"methods": methods, "units": [{"id": key, "name": name} for key, name in units.items()]}


def _association_factors(towns):
    return [key for key in ASSOCIATION_FACTORS if sum(row.get(key) is not None for row in towns) >= 3]


def township_associations(db, method, metric, units, factors):
    if metric not in METRICS:
        raise ValueError("请选择有效的扩张指标。")
    record = db.execute("SELECT expansion FROM methods WHERE id = ?", (method,)).fetchone()
    expansion = json.loads(record[0]) if record else None
    if expansion is None:
        raise ValueError("该方案尚无街镇统计。")
    towns = expansion["townships"]
    known_units = {row["unit_id"] for row in towns}
    if not isinstance(units, list) or not units or any(not isinstance(unit, str) or unit not in known_units for unit in units):
        raise ValueError("请至少选择一个当前方案的街镇。")
    available = _association_factors(towns)
    if (not isinstance(factors, list) or not factors
            or any(not isinstance(factor, str) or factor not in available for factor in factors)
            or len(set(factors)) != len(factors)):
        raise ValueError("请选择当前方案中可用的街镇特征。")
    units = set(units)
    selected = [row for row in towns if row["unit_id"] in units]
    complete = [row for row in selected if all(row.get(key) is not None for key in (metric, *factors))]
    return association_stats(method, metric, complete, factors, len(selected) - len(complete))


def association_stats(method, metric, complete, factors, dropped=0):
    """交互查询和离线发布共用相同的街镇相关系数、秩次及回归线计算。"""
    y = [row[metric] for row in complete]
    analyses = []
    for factor in factors:
        x = [row[factor] for row in complete]
        points = [[a, b, row["name"], row["unit_type"]] for a, b, row in zip(x, y, complete)]
        pearson = spearman = line = None
        if len(x) >= 3 and len(set(x)) > 1 and len(set(y)) > 1:
            pearson = correlation(x, y)
            spearman = correlation(pd.Series(x).rank().tolist(), pd.Series(y).rank().tolist())
            slope, intercept = linear_regression(x, y)
            line = [[value, slope * value + intercept] for value in (min(x), max(x))]
        analyses.append({"factor": factor, "pearson": pearson, "spearman": spearman,
                         "line": line, "points": points})
    return {"method": method, "metric": metric, "n": len(complete),
            "dropped": dropped, "analyses": analyses}


def expansion_analysis(db, metric, units):
    if metric not in METRICS:
        raise ValueError("请选择有效的街镇指标。")
    groups = {}
    for method, raw in db.execute("SELECT id, expansion FROM methods WHERE expansion != 'null'"):
        groups[method] = json.loads(raw)["townships"]
    known = {row["unit_id"] for rows in groups.values() for row in rows}
    if not isinstance(units, list) or any(not isinstance(unit, str) or unit not in known for unit in units):
        raise ValueError("街镇选择不属于当前批次。")
    selected = set(units)
    result = {}
    for method, rows in groups.items():
        rows = [row for row in rows if row["unit_id"] in selected]
        area = [row["total_area_km2"] for row in rows]
        intensity = [row["annual_intensity_pct"] for row in rows]
        values = [row[metric] for row in rows]
        aggregate = None
        if rows and all(value is not None for value in values):
            if metric == "annual_intensity_pct":
                if all(size is not None for size in area) and sum(area) > 0:
                    aggregate = sum(value * size for value, size in zip(intensity, area)) / sum(area)
            else:
                aggregate = sum(values)
        result[method] = {"rows": rows, "aggregate": aggregate}
    return {"metric": metric, "groups": result}


def driver_analysis(db, method, factors, scatter_factor):
    config = db.execute(
        "SELECT factors, bins, permutations, seed FROM driver_settings WHERE method = ?", (method,),
    ).fetchone()
    if config is None:
        raise ValueError("该方案尚未发布可重算的栅格因子。")
    known, bins, permutations, seed = config
    known = set(json.loads(known))
    if (not isinstance(factors, list) or not factors
            or any(not isinstance(factor, str) or factor not in known for factor in factors)
            or len(set(factors)) != len(factors)):
        raise ValueError("请至少选择一个当前方案的有效因子，且不要重复选择。")
    if scatter_factor not in factors:
        raise ValueError("散点图横轴必须是已勾选的因子。")
    rows = db.execute("SELECT grid_id, ueii, factors FROM driver_grid WHERE method = ? ORDER BY rowid", (method,))
    table = pd.DataFrame(
        ({"grid_id": grid_id, "ueii": ueii, **json.loads(values)} for grid_id, ueii, values in rows),
    )
    table[["ueii", *factors]] = table[["ueii", *factors]].astype(float)
    result = detect(table, factors, bins=bins, permutations=permutations, seed=seed)
    grid_ids = result.pop("grid_ids", [])
    scatter = table.set_index("grid_id").loc[grid_ids, [scatter_factor, "ueii"]]
    return {
        **result, "method": method, "selected": factors, "scatter_factor": scatter_factor,
        "scatter": [[float(x), float(y), str(grid_id)] for grid_id, (x, y) in
                    zip(scatter.index, scatter.itertuples(index=False, name=None))],
    }
