"""按固定的人工留出位置衡量地类识别效果，保留逐类错分方向和样本规模。"""

from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path
from typing import Any

import numpy as np
import rasterio

from rs_urban.contracts import ProjectContext
from rs_urban.optimized_classification.contracts import (
    CLASS_ORDER,
    GridKey,
)


def compute_confusion_matrix(
    y_true: list[int] | np.ndarray,
    y_pred: list[int] | np.ndarray,
    class_order: tuple[int, ...] = CLASS_ORDER,
) -> list[list[int]]:
    """按 class_order 建立方阵，行对应参考地类，列对应预测地类，仅累计两端都在编码表内的配对。"""
    n = len(class_order)
    class_to_idx = {c: i for i, c in enumerate(class_order)}
    matrix = [[0] * n for _ in range(n)]

    for t, p in zip(y_true, y_pred):
        t_int, p_int = int(t), int(p)
        if t_int in class_to_idx and p_int in class_to_idx:
            matrix[class_to_idx[t_int]][class_to_idx[p_int]] += 1

    return matrix


def compute_oa(matrix: list[list[int]]) -> float:
    """用对角线之和除以矩阵总数得到总体精度，空矩阵返回零。"""
    total = sum(sum(row) for row in matrix)
    if total == 0:
        return 0.0
    correct = sum(matrix[i][i] for i in range(len(matrix)))
    return float(correct / total)


def compute_pe(matrix: list[list[int]]) -> float:
    """用各类行和与列和的乘积之和除以样本数平方，估计边际分布下的期望一致率。"""
    N = sum(sum(row) for row in matrix)
    if N == 0:
        return 0.0
    n = len(matrix)
    row_sums = [sum(matrix[i][j] for j in range(n)) for i in range(n)]
    col_sums = [sum(matrix[j][i] for j in range(n)) for i in range(n)]
    numerator = sum(row_sums[i] * col_sums[i] for i in range(n))
    return float(numerator / (N * N))


def compute_kappa(matrix: list[list[int]]) -> float | None:
    """计算超出期望一致率的比例。无样本或分母接近零时返回 None。"""
    N = sum(sum(row) for row in matrix)
    if N == 0:
        return None
    oa = compute_oa(matrix)
    pe = compute_pe(matrix)
    denom = 1.0 - pe
    if abs(denom) < 1e-12:
        return None
    return float((oa - pe) / denom)


def compute_class_metrics(
    matrix: list[list[int]],
    class_order: tuple[int, ...] = CLASS_ORDER,
) -> list[dict[str, Any]]:
    """从每类的列和、行和与对角线元素分别计算精确率、召回率、F1 和参考样本数。"""
    n = len(class_order)
    metrics: list[dict[str, Any]] = []

    for i, class_id in enumerate(class_order):
        # 以建设用地为例，行和含全部参考建筑，列和含全部预测建筑，对角线才是正确识别数。
        support = sum(matrix[i][j] for j in range(n))
        pred_count = sum(matrix[j][i] for j in range(n))
        tp = matrix[i][i]

        # 参考样本缺类时无法检验召回率；若有参考但从未预测为该类，则记为全部漏判。
        if support == 0:
            precision = None
            recall = None
            f1 = None
        else:
            recall = float(tp / support)
            if pred_count == 0:
                precision = 0.0
                f1 = 0.0
            else:
                precision = float(tp / pred_count)
                if precision + recall > 0:
                    f1 = float(2.0 * precision * recall / (precision + recall))
                else:
                    f1 = 0.0

        metrics.append({
            "class_id": class_id,
            "precision": precision,
            "recall": recall,
            "f1": f1,
            "support": int(support),
        })

    return metrics


def check_oa_thresholds(
    oa: float,
    model_id: str,
    matrix: list[list[int]],
    min_th: float = 0.75,
    target_th: float = 0.88,
) -> tuple[bool | None, bool | None]:
    """仅对参考类别齐全的最终对象方案检查 OA 下限与目标，其他情况返回两个空值。"""
    if model_id != "obia_stacking":
        return None, None

    n = len(matrix)
    row_sums = [sum(matrix[i][j] for j in range(n)) for i in range(n)]
    total = sum(row_sums)
    if total == 0 or any(r == 0 for r in row_sums):
        return None, None

    meets_min = bool(oa > min_th)
    meets_tgt = bool(oa > target_th)
    return meets_min, meets_tgt


def compute_holdout_id(
    key: GridKey,
    sample_version: str,
    samples: list[dict[str, Any]],
) -> str:
    """对网格、样本版本和留出内容计算指纹，判断两次评价能否逐点配对。"""
    sorted_samples = sorted(
        samples,
        key=lambda s: (str(s.get("sample_id", "")), int(s.get("row", 0)), int(s.get("col", 0))),
    )
    records = [
        f"{s.get('sample_id', '')}:{s.get('group_id', '')}:{s.get('row', '')}:{s.get('col', '')}:{s.get('class_id', '')}"
        for s in sorted_samples
    ]
    records_str = "\n".join(records)
    key_str = f"{key.year}_{key.resolution_m}m"
    payload = f"{key_str}\n{sample_version}\n{records_str}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def evaluate_grid(
    ctx: ProjectContext,
    key: GridKey,
    maps: dict[str, Path],
    holdout_csv: Path,
    out_dir: Path,
) -> Path:
    """在一套网格的留出位置读取多幅分类图，保存逐模型混淆矩阵与逐类指标，返回评价文件路径。"""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    holdout_csv = Path(holdout_csv)

    samples: list[dict[str, Any]] = []
    if holdout_csv.is_file():
        with open(holdout_csv, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                samples.append({
                    "sample_id": row.get("sample_id", ""),
                    "group_id": row.get("group_id", ""),
                    "row": int(row["row"]),
                    "col": int(row["col"]),
                    "class_id": int(row["class_id"]),
                })

    sampling_cfg = ctx.config.get("sampling", {}) if isinstance(ctx.config, dict) else {}
    sample_version = sampling_cfg.get("sample_version", "v1")
    holdout_id = compute_holdout_id(key, sample_version, samples)

    distinct_groups = {s["group_id"] for s in samples if s.get("group_id")}
    group_count = len(distinct_groups)
    sample_count = len(samples)

    eval_cfg = ctx.config.get("evaluation", {}) if isinstance(ctx.config, dict) else {}
    min_oa_th = float(eval_cfg.get("minimum_oa_exclusive", 0.75))
    target_oa_th = float(eval_cfg.get("target_oa_exclusive", 0.88))

    model_order_prio = {"svm_6band": 1, "rf_indices": 2, "obia_stacking": 3}
    sorted_model_ids = sorted(maps.keys(), key=lambda m: model_order_prio.get(m, 99))

    evaluations: list[dict[str, Any]] = []

    for model_id in sorted_model_ids:
        raster_path = Path(maps[model_id])
        if not raster_path.is_file():
            raise FileNotFoundError(f"Model prediction raster for '{model_id}' not found: {raster_path}")

        with rasterio.open(raster_path) as src:
            arr = src.read(1)

        y_true: list[int] = []
        y_pred: list[int] = []
        for s in samples:
            r = s["row"]
            c = s["col"]
            y_true.append(s["class_id"])
            if 0 <= r < arr.shape[0] and 0 <= c < arr.shape[1]:
                y_pred.append(int(arr[r, c]))
            else:
                y_pred.append(0)

        matrix = compute_confusion_matrix(y_true, y_pred, CLASS_ORDER)
        oa = compute_oa(matrix)
        kappa = compute_kappa(matrix)
        class_metrics = compute_class_metrics(matrix, CLASS_ORDER)
        meets_min, meets_tgt = check_oa_thresholds(
            oa=oa,
            model_id=model_id,
            matrix=matrix,
            min_th=min_oa_th,
            target_th=target_oa_th,
        )

        eval_item = {
            "year": key.year,
            "resolution_m": key.resolution_m,
            "model_id": model_id,
            "holdout_id": holdout_id,
            "sample_count": sample_count,
            "group_count": group_count,
            "oa": oa,
            "kappa": kappa,
            "confusion_matrix": matrix,
            "class_metrics": class_metrics,
            "meets_minimum": meets_min,
            "meets_target": meets_tgt,
        }
        evaluations.append(eval_item)

        conf_csv_path = out_dir / f"confusion_{model_id}.csv"
        with open(conf_csv_path, "w", encoding="utf-8", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["true_class"] + [f"pred_{c}" for c in CLASS_ORDER])
            for i, c in enumerate(CLASS_ORDER):
                writer.writerow([c, *matrix[i]])

        metrics_csv_path = out_dir / f"metrics_{model_id}.csv"
        with open(metrics_csv_path, "w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(
                f,
                fieldnames=["class_id", "precision", "recall", "f1", "support"],
            )
            writer.writeheader()
            for row_m in class_metrics:
                writer.writerow({
                    "class_id": row_m["class_id"],
                    "precision": "" if row_m["precision"] is None else row_m["precision"],
                    "recall": "" if row_m["recall"] is None else row_m["recall"],
                    "f1": "" if row_m["f1"] is None else row_m["f1"],
                    "support": row_m["support"],
                })

    eval_json_path = out_dir / "evaluation.json"
    evaluation_result = {
        "class_order": list(CLASS_ORDER),
        "minimum_oa_exclusive": min_oa_th,
        "target_oa_exclusive": target_oa_th,
        "evaluations": evaluations,
    }
    with open(eval_json_path, "w", encoding="utf-8") as f:
        json.dump(evaluation_result, f, indent=2, ensure_ascii=False)

    return eval_json_path
