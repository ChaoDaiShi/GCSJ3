"""独立精度评价与质量判定单元测试 (C08)。

测试覆盖范围：
1. 标准混淆矩阵 [[9,1,0,0],[1,9,0,0],[0,0,9,1],[0,0,1,9]] 的 OA 与 Kappa 理论值精确核对；
2. 0.75 最低门槛与 0.88 目标门槛的严格大于判定；
3. 基线对照模型 (svm_6band, rf_indices) 恒为 null，15m 模型单独评价；
4. 零分母 (Kappa 分母为0)、无预测类别、缺真值类等边界条件；
5. evaluate_grid 端到端测试（生成符合 backend-api.md 规范的 evaluation.json 及相关 CSV）。
"""

from __future__ import annotations

import csv
import json
import math
from pathlib import Path

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin

pytestmark = [
    pytest.mark.filterwarnings("ignore::PendingDeprecationWarning"),
    pytest.mark.filterwarnings("ignore::rasterio.errors.RasterioDeprecationWarning"),
    pytest.mark.filterwarnings("ignore::RuntimeWarning"),
]

from rs_urban.contracts import ProjectContext
from rs_urban.optimized_classification.contracts import (
    CLASS_ORDER,
    GridKey,
)
from rs_urban.optimized_classification.evaluation import (
    check_oa_thresholds,
    compute_class_metrics,
    compute_confusion_matrix,
    compute_holdout_id,
    compute_kappa,
    compute_oa,
    compute_pe,
    evaluate_grid,
)
from tests.optimized_classification.factory import make_case


def test_standard_confusion_matrix_and_kappa() -> None:
    """验证标准混淆矩阵的 OA 严格等于 0.9，Kappa 精确等于 13/15 (~0.8666666667)。"""
    matrix = [
        [9, 1, 0, 0],
        [1, 9, 0, 0],
        [0, 0, 9, 1],
        [0, 0, 1, 9],
    ]
    oa = compute_oa(matrix)
    pe = compute_pe(matrix)
    kappa = compute_kappa(matrix)

    # 1. OA 核对
    assert oa == 0.9
    assert pe == 0.25  # 4 * (10 * 10) / 1600 = 400 / 1600 = 0.25

    # 2. Kappa 核对: (0.9 - 0.25) / (1 - 0.25) = 0.65 / 0.75 = 13 / 15
    assert kappa is not None
    assert math.isclose(kappa, 13.0 / 15.0, rel_tol=1e-9)

    # 3. 逐类指标核对
    metrics = compute_class_metrics(matrix, CLASS_ORDER)
    assert len(metrics) == 4
    for m in metrics:
        assert m["support"] == 10
        assert math.isclose(m["precision"], 0.9, rel_tol=1e-9)
        assert math.isclose(m["recall"], 0.9, rel_tol=1e-9)
        assert math.isclose(m["f1"], 0.9, rel_tol=1e-9)


def test_strict_greater_than_thresholds() -> None:
    """验证 0.75 与 0.88 的严格大于判定逻辑。"""
    matrix_full = [
        [10, 0, 0, 0],
        [0, 10, 0, 0],
        [0, 0, 10, 0],
        [0, 0, 10, 0],
    ]  # 四类均有样本

    # 1. 0.75 严格大于门槛测试
    meets_min, meets_tgt = check_oa_thresholds(0.75, "obia_stacking", matrix_full)
    assert meets_min is False  # 恰好等于 0.75 按未达标处理
    assert meets_tgt is False

    meets_min_plus, _ = check_oa_thresholds(0.750001, "obia_stacking", matrix_full)
    assert meets_min_plus is True

    meets_min_minus, _ = check_oa_thresholds(0.749999, "obia_stacking", matrix_full)
    assert meets_min_minus is False

    # 2. 0.88 严格大于优化目标测试
    _, meets_tgt_exact = check_oa_thresholds(0.88, "obia_stacking", matrix_full)
    assert meets_tgt_exact is False  # 恰好等于 0.88 按未达标处理

    _, meets_tgt_plus = check_oa_thresholds(0.880001, "obia_stacking", matrix_full)
    assert meets_tgt_plus is True

    _, meets_tgt_minus = check_oa_thresholds(0.879999, "obia_stacking", matrix_full)
    assert meets_tgt_minus is False


def test_baseline_models_have_none_judgments() -> None:
    """验证基线对照模型（svm_6band 与 rf_indices）的门槛判定恒为 None。"""
    matrix_full = [
        [10, 0, 0, 0],
        [0, 10, 0, 0],
        [0, 0, 10, 0],
        [0, 0, 10, 0],
    ]

    for model_id in ("svm_6band", "rf_indices"):
        meets_min, meets_tgt = check_oa_thresholds(0.95, model_id, matrix_full)
        assert meets_min is None
        assert meets_tgt is None


def test_zero_denominator_and_missing_class_edge_cases() -> None:
    """验证 Kappa 零分母、空矩阵及缺类边界情况。"""
    # 1. Kappa 零分母 (所有样本属于同单一类别，pe=1.0)
    single_class_matrix = [
        [40, 0, 0, 0],
        [0, 0, 0, 0],
        [0, 0, 0, 0],
        [0, 0, 0, 0],
    ]
    assert compute_oa(single_class_matrix) == 1.0
    assert compute_pe(single_class_matrix) == 1.0
    assert compute_kappa(single_class_matrix) is None

    # 2. 空矩阵 (N=0)
    empty_matrix = [[0] * 4 for _ in range(4)]
    assert compute_oa(empty_matrix) == 0.0
    assert compute_pe(empty_matrix) == 0.0
    assert compute_kappa(empty_matrix) is None

    # 3. 独立留出集缺类 (类别 4 样本数 support 为 0)
    missing_class_matrix = [
        [10, 0, 0, 0],
        [0, 10, 0, 0],
        [0, 0, 10, 0],
        [0, 0, 0, 0],  # 类别 4 无样本
    ]
    metrics = compute_class_metrics(missing_class_matrix, CLASS_ORDER)
    c4_metric = metrics[3]
    assert c4_metric["class_id"] == 4
    assert c4_metric["support"] == 0
    assert c4_metric["precision"] is None
    assert c4_metric["recall"] is None
    assert c4_metric["f1"] is None

    # 缺类时即便 OA 很高，obia_stacking 判定也必须为 None（评价不完整）
    meets_min, meets_tgt = check_oa_thresholds(0.95, "obia_stacking", missing_class_matrix)
    assert meets_min is None
    assert meets_tgt is None

    # 4. 某类有真实样本但模型完全未预测出该类别 (pred_count == 0)
    no_pred_matrix = [
        [10, 0, 0, 0],
        [0, 10, 0, 0],
        [0, 0, 10, 0],
        [5, 5, 0, 0],  # 类别 4 的 10 个样本全部被误分为类 1 与类 2
    ]
    metrics_no_pred = compute_class_metrics(no_pred_matrix, CLASS_ORDER)
    c4_np = metrics_no_pred[3]
    assert c4_np["class_id"] == 4
    assert c4_np["support"] == 10
    assert c4_np["precision"] == 0.0
    assert c4_np["recall"] == 0.0
    assert c4_np["f1"] == 0.0


def test_compute_holdout_id_stability() -> None:
    """验证 holdout_id 的稳定性与 SHA-256 格式。"""
    key = GridKey(2021, 30)
    samples = [
        {"sample_id": "s2", "group_id": "g1", "row": 10, "col": 20, "class_id": 1},
        {"sample_id": "s1", "group_id": "g2", "row": 5, "col": 15, "class_id": 2},
    ]
    h1 = compute_holdout_id(key, "v1", samples)
    # 打乱原始列表顺序后计算，生成的哈希应严格一致
    samples_reversed = list(reversed(samples))
    h2 = compute_holdout_id(key, "v1", samples_reversed)

    assert len(h1) == 64
    assert h1 == h2

    # 更换版本后哈希必须改变
    h3 = compute_holdout_id(key, "v2", samples)
    assert h1 != h3


def test_evaluate_grid_end_to_end(tmp_path: Path) -> None:
    """使用小型模拟栅格与留出表验证 evaluate_grid 端到端执行及文件输出规范。"""
    test_ctx = make_case(tmp_path)
    grid_key_30m = GridKey(2021, 30)

    # 1. 创建小型 10x10 栅格作为模拟分类图
    height, width = 10, 10
    transform = from_origin(500000.0, 3401440.0, 30.0, 30.0)
    crs = "EPSG:32648"

    raster_dir = tmp_path / "test_rasters"
    raster_dir.mkdir(parents=True, exist_ok=True)

    # 创建完美分类栅格（obia）与带少量误差的对照栅格（svm, rf）
    base_arr = np.zeros((height, width), dtype=np.uint8)
    base_arr[0:2, :] = 1
    base_arr[2:4, :] = 2
    base_arr[4:6, :] = 3
    base_arr[6:8, :] = 4

    maps_30m: dict[str, Path] = {}
    for model_name, err in [("svm_6band", 2), ("rf_indices", 1), ("obia_stacking", 0)]:
        arr = base_arr.copy()
        if err > 0:
            arr[0, 0:err] = 2  # 制造少量错分
        p = raster_dir / f"{model_name}.tif"
        with rasterio.open(
            p, "w", driver="GTiff", height=height, width=width, count=1,
            dtype=np.uint8, crs=crs, transform=transform, nodata=0,
        ) as dst:
            dst.write(arr, 1)
        maps_30m[model_name] = p

    # 2. 构造 4 类齐全的留出验证 CSV
    holdout_csv = tmp_path / "holdout_pixels.csv"
    with open(holdout_csv, "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["sample_id", "group_id", "row", "col", "class_id", "origin"])
        for cid in (1, 2, 3, 4):
            r = (cid - 1) * 2
            for c in range(5):
                writer.writerow([f"s_{cid}_{c}", f"grp_{cid}", r, c, cid, "manual"])

    # 3. 运行 30m 三模型评价
    out_dir_30m = tmp_path / "eval_30m"
    json_path = evaluate_grid(test_ctx, grid_key_30m, maps_30m, holdout_csv, out_dir_30m)

    assert json_path.is_file()
    with open(json_path, "r", encoding="utf-8") as f:
        eval_payload = json.load(f)

    assert eval_payload["class_order"] == [1, 2, 3, 4]
    assert eval_payload["minimum_oa_exclusive"] == 0.75
    assert eval_payload["target_oa_exclusive"] == 0.88
    evals = eval_payload["evaluations"]
    assert len(evals) == 3

    # 验证三模型使用相同的 holdout_id
    holdout_ids = {e["holdout_id"] for e in evals}
    assert len(holdout_ids) == 1
    assert len(next(iter(holdout_ids))) == 64

    # 验证模型特定判定
    svm_eval = next(e for e in evals if e["model_id"] == "svm_6band")
    assert svm_eval["meets_minimum"] is None
    assert svm_eval["meets_target"] is None

    obia_eval = next(e for e in evals if e["model_id"] == "obia_stacking")
    assert obia_eval["oa"] == 1.0
    assert obia_eval["meets_minimum"] is True
    assert obia_eval["meets_target"] is True

    # 验证 CSV 导出产物
    for m in ("svm_6band", "rf_indices", "obia_stacking"):
        assert (out_dir_30m / f"confusion_{m}.csv").is_file()
        assert (out_dir_30m / f"metrics_{m}.csv").is_file()

    # 4. 单独对 15m 进行评价（仅含 obia_stacking）
    grid_key_15m = GridKey(2021, 15)
    maps_15m = {"obia_stacking": maps_30m["obia_stacking"]}
    out_dir_15m = tmp_path / "eval_15m"
    json_15m_path = evaluate_grid(test_ctx, grid_key_15m, maps_15m, holdout_csv, out_dir_15m)

    with open(json_15m_path, "r", encoding="utf-8") as f:
        eval_payload_15m = json.load(f)

    assert len(eval_payload_15m["evaluations"]) == 1
    assert eval_payload_15m["evaluations"][0]["model_id"] == "obia_stacking"
    assert eval_payload_15m["evaluations"][0]["resolution_m"] == 15
