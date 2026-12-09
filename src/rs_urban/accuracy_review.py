"""Recompute classification metrics for selected reference classes."""

from __future__ import annotations

import json
from collections import defaultdict


def store_accuracy(db, methods):
    db.executescript("""
        CREATE TABLE accuracy_reports (
            method TEXT, year INTEGER, truth TEXT, prediction TEXT, metadata TEXT,
            PRIMARY KEY (method, year)
        );
        CREATE TABLE accuracy_counts (
            method TEXT, year INTEGER, truth INTEGER, column_index INTEGER, pixels INTEGER,
            PRIMARY KEY (method, year, truth, column_index)
        );
    """)
    for method in methods:
        codes = [item["code"] for item in method.get("classes", [])]
        for score in method.get("accuracy", []):
            matrix = score.get("confusion")
            if matrix is None:
                continue
            columns = score.get("confusion_columns", codes)
            if len(matrix) != len(codes) or any(len(row) != len(columns) for row in matrix):
                raise ValueError(f"Confusion matrix shape does not match the legend: {method['id']} {score['year']}")
            scope = (method["id"], score["year"])
            metadata = {key: score[key] for key in ("holdout_sha256", "feature_names") if key in score}
            db.execute("INSERT INTO accuracy_reports VALUES (?, ?, ?, ?, ?)", (
                *scope, json.dumps(codes), json.dumps(columns), json.dumps(metadata),
            ))
            db.executemany("INSERT INTO accuracy_counts VALUES (?, ?, ?, ?, ?)", (
                (*scope, code, column, pixels)
                for code, row in zip(codes, matrix) for column, pixels in enumerate(row)
            ))


def review_accuracy(db, classes):
    reports = db.execute(
        "SELECT method, year, truth, prediction, metadata FROM accuracy_reports ORDER BY method, year",
    ).fetchall()
    available = {code for report in reports for code in json.loads(report[2])}
    if classes is not None and (
        not isinstance(classes, list) or not classes
        or any(type(code) is not int or code not in available for code in classes)
        or len(set(classes)) != len(classes)
    ):
        raise ValueError("请从此批次选择至少一个有效的真值类别。")

    methods = defaultdict(list)
    for method, year, raw_truth, raw_columns, metadata in reports:
        truth = [code for code in json.loads(raw_truth) if classes is None or code in classes]
        if not truth:
            continue
        columns = json.loads(raw_columns)
        placeholders = ", ".join("?" for _ in truth)
        cells = db.execute(
            f"""SELECT truth, column_index, pixels FROM accuracy_counts
                WHERE method = ? AND year = ? AND truth IN ({placeholders})""",
            (method, year, *truth),
        )
        rows = {code: [0] * len(columns) for code in truth}
        for code, column, count in cells:
            rows[code][column] = count
        matrix = list(rows.values())
        score = _review_metrics(truth, columns, matrix)
        methods[method].append({
            **json.loads(metadata), **score, "year": year, "truth_codes": truth,
            "confusion_columns": columns, "confusion": matrix,
        })
    return {"methods": dict(methods), "classes": classes}


def _review_metrics(truth, columns, matrix):
    predicted = dict(zip(columns, map(sum, zip(*matrix))))
    n = sum(predicted.values())
    hits = 0
    expected_pairs = 0
    metrics = []
    for code, row in zip(truth, matrix):
        hit = row[columns.index(code)] if code in columns else 0
        support = sum(row)
        guesses = predicted.get(code, 0)
        hits += hit
        expected_pairs += support * guesses
        metrics.append({
            "code": code, "support": support, "precision": hit / guesses if guesses else None,
            "recall": hit / support if support else None,
            "f1": 2 * hit / (support + guesses) if support + guesses else None,
        })
    built_f1 = next((entry["f1"] for entry in metrics if entry["code"] == 1), None)
    denominator = n * n - expected_pairs
    return {
        "n": n, "errors": n - hits, "oa": hits / n if n else None, "built_up_f1": built_f1,
        "kappa": (hits * n - expected_pairs) / denominator if denominator else None,
        "coverage": 1 - predicted.get("unclassified", 0) / n if n else None,
        "class_metrics": metrics,
    }
