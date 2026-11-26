"""独立精度评价与质量判定模块 (C08)。

依据 2026-11-10 优化分类并发开发计划 (C08 契约要求) 与 08-backend-api.md 接口规范：
1. 计算冻结独立留出集 SHA-256 哈希 holdout_id（基于网格标识、样本版本和排序后的留出样本记录）；
2. 逐模型按完全相同的留出点坐标从分类栅格提取预测地类，构建 4x4 混淆矩阵（行是真值 1..4，列是预测 1..4）；
3. 计算总体精度 (OA)、期望一致性 (pe)、Kappa 系数与逐类别 Precision, Recall, F1, Support；
4. 严格执行准入门槛核验：minimum_oa_exclusive = 0.75, target_oa_exclusive = 0.88。
   仅对 "obia_stacking" 返回 meets_minimum 与 meets_target 布尔判定；对照模型 svm_6band 与 rf_indices 均为 None；
   留出样本缺类时判定亦为 None（页面显示「评价不完整」）；
5. 导出 evaluation.json、confusion_{model_id}.csv 与 metrics_{model_id}.csv，返回 evaluation.json 路径。
"""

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
    """构建 NxN 混淆矩阵（行代表真实地类，列代表模型预测地类）。

    Args:
        y_true: 真实地类标签序列。
        y_pred: 预测地类标签序列。
        class_order: 地类编码排列顺序，默认为 (1, 2, 3, 4)。

    Returns:
        list[list[int]]: NxN 混淆矩阵二维列表。
    """
    n = len(class_order)
    class_to_idx = {c: i for i, c in enumerate(class_order)}
    matrix = [[0] * n for _ in range(n)]

    # 仅把真实值和预测值均为 1–4 的配对计入四类矩阵。预测 0（缺测）会被排除。
    for t, p in zip(y_true, y_pred):
        t_int, p_int = int(t), int(p)
        if t_int in class_to_idx and p_int in class_to_idx:
            matrix[class_to_idx[t_int]][class_to_idx[p_int]] += 1

    return matrix


def compute_oa(matrix: list[list[int]]) -> float:
    """计算总体分类精度 (Overall Accuracy, OA)。

    OA = 对角线像元之和 / 总样本数 N

    Args:
        matrix: 混淆矩阵二维列表。

    Returns:
        float: 总体精度，范围 [0.0, 1.0]。若无样本则返回 0.0。
    """
    total = sum(sum(row) for row in matrix)
    if total == 0:
        return 0.0
    correct = sum(matrix[i][i] for i in range(len(matrix)))
    return float(correct / total)


def compute_pe(matrix: list[list[int]]) -> float:
    """计算随机偶然一致性概率期望 (pe)。

    pe = sum(行和_i * 列和_i) / N^2

    Args:
        matrix: 混淆矩阵二维列表。

    Returns:
        float: 期望偶然一致率。若无样本则返回 0.0。
    """
    N = sum(sum(row) for row in matrix)
    if N == 0:
        return 0.0
    n = len(matrix)
    row_sums = [sum(matrix[i][j] for j in range(n)) for i in range(n)]
    col_sums = [sum(matrix[j][i] for j in range(n)) for i in range(n)]
    numerator = sum(row_sums[i] * col_sums[i] for i in range(n))
    return float(numerator / (N * N))


def compute_kappa(matrix: list[list[int]]) -> float | None:
    """计算 Kappa 一致性系数。

    Kappa = (OA - pe) / (1 - pe)

    若分母 (1 - pe) 等于 0 或总样本数 N 为 0，根据契约规范返回 None。

    Args:
        matrix: 混淆矩阵二维列表。

    Returns:
        float | None: Kappa 系数值或 None。
    """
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
    """根据混淆矩阵计算各类别查准率 (Precision)、查全率 (Recall)、F1 分数与样本支持量 (Support)。

    契约空值规则：
    - 某类无真实样本 (support == 0) 时，recall 与 f1 记为 None，未定义的 precision 亦为 None；
    - 某类有真实样本 (support > 0) 但模型无任何预测 (pred_count == 0) 时，precision 与 f1 记为 0.0，recall 记为 0.0。

    Args:
        matrix: 混淆矩阵二维列表。
        class_order: 类别编码元组。

    Returns:
        list[dict[str, Any]]: 各类精度指标字典列表。
    """
    n = len(class_order)
    metrics: list[dict[str, Any]] = []

    for i, class_id in enumerate(class_order):
        support = sum(matrix[i][j] for j in range(n))
        pred_count = sum(matrix[j][i] for j in range(n))
        tp = matrix[i][i]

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
    """严格检验总体分类精度是否满足准入门槛与优化目标。

    规范要求：
    - 对照模型 ("svm_6band", "rf_indices") 仅作消融对照，meets_minimum 与 meets_target 恒为 None；
    - 优化模型 ("obia_stacking")：
      - 若独立留出样本缺类（任一类 support == 0）或无样本，两判定为 None（评价不完整）；
      - 否则 meets_minimum = bool(OA > 0.75)，meets_target = bool(OA > 0.88)（严格大于比较）。

    Args:
        oa: 总体分类精度。
        model_id: 模型标识字符串。
        matrix: 混淆矩阵。
        min_th: 最低验收准入门槛，默认 0.75。
        target_th: 优化分类目标门槛，默认 0.88。

    Returns:
        tuple[bool | None, bool | None]: (meets_minimum, meets_target)
    """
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
    """基于网格规格、样本版本及排序后的留出样本记录生成独立留出集 SHA-256 唯一指纹。

    确保同年同网格下的三个模型评价输入完全一致。

    Args:
        key: 网格规格标识。
        sample_version: 样本版本字符串。
        samples: 留出点记录列表，包含 sample_id, group_id, row, col, class_id 等字段。

    Returns:
        str: 64 位十六进制 SHA-256 哈希字符串。
    """
    # 先排序，再将样本身份、空间分组、像元位置和真实类别序列化，因此 CSV 的行顺序变化不改指纹。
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
    """对单个网格规格执行独立精度评价与质量判定 (C08 阶段公共入口)。

    Args:
        ctx: 项目运行上下文。
        key: 目标网格规格 (GridKey)。
        maps: 该网格各模型的预测栅格路径映射字典 (如 {"svm_6band": p1, "rf_indices": p2, "obia_stacking": p3})。
        holdout_csv: 独立留出点 CSV 文件路径。
        out_dir: 评价产物输出目录路径 (如 reports/optimized_classification/{run_id}/{year}/{resolution_m}m/evaluation/)。

    Returns:
        Path: 输出的 evaluation.json 绝对路径。
    """
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    holdout_csv = Path(holdout_csv)

    # 1. 读取独立留出验证样本表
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

    # 2. 获取样本版本与配置参数并计算 holdout_id
    sampling_cfg = ctx.config.get("sampling", {}) if isinstance(ctx.config, dict) else {}
    sample_version = sampling_cfg.get("sample_version", "v1")
    holdout_id = compute_holdout_id(key, sample_version, samples)

    distinct_groups = {s["group_id"] for s in samples if s.get("group_id")}
    group_count = len(distinct_groups)
    sample_count = len(samples)

    eval_cfg = ctx.config.get("evaluation", {}) if isinstance(ctx.config, dict) else {}
    min_oa_th = float(eval_cfg.get("minimum_oa_exclusive", 0.75))
    target_oa_th = float(eval_cfg.get("target_oa_exclusive", 0.88))

    # 3. 规范模型遍历顺序（基线对照优先，OBIA 优化居后）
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
            # holdout_id 标识对照所用的留出集，sample_count 计样本行，group_count 计独立空间组。
            # OA 的分母是矩阵内有效配对数，sample_count 是留出表行数，二者因缺测可能不同。
            # kappa 调整按边际类频率得到的随机一致性。
            # confusion_matrix 行是真值、列是预测。class_metrics 展开每类的 precision、recall、F1 和 support。
            # meets_minimum / meets_target 为门槛判断。None 表示当前模型或数据未产生该判断。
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

        # 4. 导出单独的混淆矩阵与逐类指标 CSV 文件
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

    # 5. 导出符合 08-backend-api.md 规范的 evaluation.json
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
