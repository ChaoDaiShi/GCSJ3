"""优化分类阶段命令与全流程测试闭环单元/集成测试 (C10 & C11)。

测试覆盖范围：
1. 依据 make_case 构建完整隔离的测试工程；
2. 逐阶段通过命令行接口 (main) 调用流水线：
   freeze-split -> prepare -> classify -> evaluate -> export；
3. 测试 stage all 一键端到端运行所有三个规格网格 (1992 30m, 2021 30m, 2021 15m)，
   核验完整的产物链条、run-manifest.json、accuracy.json、Shapefile 压缩包与分类地图 PNG；
4. 验证跨批次可重现性（相同夹具使用不同 run_id 二次运行，输出一致）；
5. 验证参数错误与边界非法输入的退出状态码。
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
import rasterio

pytestmark = [
    pytest.mark.filterwarnings("ignore::PendingDeprecationWarning"),
    pytest.mark.filterwarnings("ignore::rasterio.errors.RasterioDeprecationWarning"),
    pytest.mark.filterwarnings("ignore::UserWarning"),
    pytest.mark.filterwarnings("ignore::RuntimeWarning"),
    pytest.mark.filterwarnings("ignore::DeprecationWarning"),
]

from rs_urban.contracts import ProjectContext
from rs_urban.optimized_classification.__main__ import main
from rs_urban.optimized_classification.contracts import (
    GridKey,
)
from tests.optimized_classification.factory import make_case


def _setup_test_env(ctx: ProjectContext) -> tuple[Path, Path]:
    """为隔离测试工作区生成固化 .env 与配置文件路径。"""
    cfg_path = ctx.root / "configs" / "optimized_classification.toml"
    env_path = ctx.root / ".env"
    env_content = f"""
RS_DATA_ROOT={ctx.data.resolve().as_posix()}
RS_OUTPUT_ROOT={ctx.outputs.resolve().as_posix()}
RS_REPORT_ROOT={ctx.reports.resolve().as_posix()}
RS_SCRATCH_ROOT={ctx.scratch.resolve().as_posix()}
"""
    env_path.write_text(env_content, encoding="utf-8")
    return cfg_path, env_path


def test_step_by_step_cli_execution(tmp_path: Path) -> None:
    """验证逐阶段调用 CLI 命令 (freeze-split -> prepare -> classify -> evaluate -> export) 闭环。"""
    case_root = tmp_path / "step_case"
    ctx = make_case(case_root)
    cfg_path, env_path = _setup_test_env(ctx)
    run_id = "test-step-20261110-r01"

    base_args = [
        "--config", str(cfg_path),
        "--env-file", str(env_path),
        "--run-id", run_id,
        "--root-dir", str(ctx.root),
    ]

    # 1. 阶段 1: freeze-split
    code = main(base_args + ["--stage", "freeze-split"])
    assert code == 0
    split_json = ctx.reports / "optimized_classification" / run_id / "samples" / "split.json"
    assert split_json.is_file()

    # 2. 阶段 2~4: 遍历三种规格网格依次执行 prepare -> classify -> evaluate
    grids = [GridKey(1992, 30), GridKey(2021, 30), GridKey(2021, 15)]
    for key in grids:
        year, res = key.year, key.resolution_m
        grid_args = ["--year", str(year), "--resolution", str(res)]

        # 2.1 prepare
        code = main(base_args + ["--stage", "prepare"] + grid_args)
        assert code == 0
        train_csv = ctx.outputs / "optimized_classification" / run_id / str(year) / f"{res}m" / "samples" / "train_pixels.csv"
        holdout_mask = ctx.outputs / "optimized_classification" / run_id / str(year) / f"{res}m" / "samples" / "holdout_mask.tif"
        holdout_csv = ctx.reports / "optimized_classification" / run_id / str(year) / f"{res}m" / "holdout" / "holdout_pixels.csv"
        assert train_csv.is_file()
        assert holdout_mask.is_file()
        assert holdout_csv.is_file()

        # 2.2 classify
        code = main(base_args + ["--stage", "classify"] + grid_args)
        assert code == 0
        final_tif = ctx.outputs / "optimized_classification" / run_id / str(year) / f"{res}m" / "final" / f"lulc_{year}_{res}m.tif"
        assert final_tif.is_file()
        if res == 30:
            assert (ctx.outputs / "optimized_classification" / run_id / str(year) / f"{res}m" / "baselines" / "svm_6band.tif").is_file()
            assert (ctx.outputs / "optimized_classification" / run_id / str(year) / f"{res}m" / "baselines" / "rf_indices.tif").is_file()

        # 2.3 evaluate
        code = main(base_args + ["--stage", "evaluate"] + grid_args)
        assert code == 0
        eval_json = ctx.reports / "optimized_classification" / run_id / str(year) / f"{res}m" / "evaluation" / "evaluation.json"
        assert eval_json.is_file()

    # 3. 阶段 5: export
    code = main(base_args + ["--stage", "export"])
    assert code == 0

    # 核验发布产物
    publish_dir = ctx.outputs / "optimized_classification" / run_id / "publish" / "runs" / run_id
    index_json = publish_dir / "classification-index.json"
    accuracy_json = publish_dir / "accuracy.json"
    assert index_json.is_file()
    assert accuracy_json.is_file()

    # 核验运行清单 run-manifest.json
    manifest_json = ctx.reports / "optimized_classification" / run_id / "run-manifest.json"
    assert manifest_json.is_file()
    with open(manifest_json, "r", encoding="utf-8") as f:
        manifest = json.load(f)

    assert manifest["run_id"] == run_id
    assert "commands" in manifest
    assert len(manifest["commands"]) >= 10  # 1(freeze) + 3*3(grid stages) + 1(export)
    assert len(manifest["checks"]) == 3
    assert len(manifest["artifacts"]) > 0


def test_stage_all_end_to_end_and_manifest(tmp_path: Path) -> None:
    """测试 stage all 一键端到端运行所有三个规格网格与运行清单交付规范。"""
    case_root = tmp_path / "all_case"
    ctx = make_case(case_root)
    cfg_path, env_path = _setup_test_env(ctx)
    run_id = "test-all-20261110-r01"

    # 执行 stage all
    code = main([
        "--config", str(cfg_path),
        "--env-file", str(env_path),
        "--run-id", run_id,
        "--stage", "all",
        "--root-dir", str(ctx.root),
    ])
    assert code == 0

    # 1. 验证运行清单文件 run-manifest.json 规范与契约字段
    manifest_path = ctx.reports / "optimized_classification" / run_id / "run-manifest.json"
    assert manifest_path.is_file()

    with open(manifest_path, "r", encoding="utf-8") as f:
        manifest = json.load(f)

    for field in (
        "run_id",
        "code_revision",
        "method_revision",
        "sample_version",
        "split_id",
        "inputs",
        "commands",
        "artifacts",
        "checks",
    ):
        assert field in manifest, f"Missing field '{field}' in run-manifest.json"

    assert manifest["run_id"] == run_id
    assert manifest["method_revision"] == "xindu_opt_v1.0"
    assert manifest["sample_version"] == "v1"

    # 2. 验证 checks 结构与状态
    checks = manifest["checks"]
    assert len(checks) == 3
    grid_checks = {(c["year"], c["resolution_m"]): c for c in checks}
    for key in ((1992, 30), (2021, 30), (2021, 15)):
        assert key in grid_checks
        check_item = grid_checks[key]
        assert check_item["status"] in ("passed", "below_minimum", "incomplete_evaluation")
        assert "evidence_path" in check_item
        assert check_item["evidence_path"].endswith("evaluation.json")

    # 3. 验证 artifacts 结构与 SHA-256
    artifacts = manifest["artifacts"]
    assert len(artifacts) >= 15
    for art in artifacts:
        assert "path" in art
        assert "size_bytes" in art
        assert "sha256" in art
        assert art["size_bytes"] > 0
        assert len(art["sha256"]) == 64

    # 4. 验证发布交付包与精度文件
    publish_dir = ctx.outputs / "optimized_classification" / run_id / "publish" / "runs" / run_id
    files_dir = publish_dir / "files"
    assert files_dir.is_dir()

    accuracy_path = publish_dir / "accuracy.json"
    assert accuracy_path.is_file()
    with open(accuracy_path, "r", encoding="utf-8") as f:
        acc_doc = json.load(f)
    assert acc_doc["run_id"] == run_id
    assert "evaluations" in acc_doc["data"]

    # 5. 验证分类地图 PNG 与 Shapefile 压缩包
    for year, res in ((1992, 30), (2021, 30), (2021, 15)):
        if (year, res) in grid_checks and grid_checks[(year, res)]["status"] == "passed":
            zip_p = files_dir / f"lulc_{year}_{res}m.zip"
            png_p = files_dir / f"lulc_{year}_{res}m.png"
            assert zip_p.is_file()
            assert png_p.is_file()

    # 6. 验证消融图件是否存在（若 2021 30m 通过）
    if grid_checks[(2021, 30)]["status"] == "passed":
        ablation_png = files_dir / "fig02_ablation.png"
        assert ablation_png.is_file()


def test_cross_batch_reproducibility(tmp_path: Path) -> None:
    """验证跨批次可重现性（相同夹具使用不同 run_id 二次运行，输出一致）。"""
    case_root = tmp_path / "repro_case"
    ctx = make_case(case_root)
    cfg_path, env_path = _setup_test_env(ctx)

    run_id_1 = "run-repro-01"
    run_id_2 = "run-repro-02"

    # 执行批次 1
    code1 = main([
        "--config", str(cfg_path),
        "--env-file", str(env_path),
        "--run-id", run_id_1,
        "--stage", "all",
        "--root-dir", str(ctx.root),
    ])
    assert code1 == 0

    # 执行批次 2
    code2 = main([
        "--config", str(cfg_path),
        "--env-file", str(env_path),
        "--run-id", run_id_2,
        "--stage", "all",
        "--root-dir", str(ctx.root),
    ])
    assert code2 == 0

    # 1. 验证两批次的 split.json 分组分配完全相同
    split_1_path = ctx.reports / "optimized_classification" / run_id_1 / "samples" / "split.json"
    split_2_path = ctx.reports / "optimized_classification" / run_id_2 / "samples" / "split.json"
    with open(split_1_path, "r", encoding="utf-8") as f1, open(split_2_path, "r", encoding="utf-8") as f2:
        s1 = json.load(f1)
        s2 = json.load(f2)
    assert s1["groups"] == s2["groups"]

    # 2. 验证两批次的 2021 30m 最终栅格像元预测完全一致
    tif_1 = ctx.outputs / "optimized_classification" / run_id_1 / "2021" / "30m" / "final" / "lulc_2021_30m.tif"
    tif_2 = ctx.outputs / "optimized_classification" / run_id_2 / "2021" / "30m" / "final" / "lulc_2021_30m.tif"
    assert tif_1.is_file() and tif_2.is_file()

    with rasterio.open(tif_1) as src1, rasterio.open(tif_2) as src2:
        arr1 = src1.read(1)
        arr2 = src2.read(1)
    assert np.array_equal(arr1, arr2)

    # 3. 验证两批次的独立评价指标完全一致
    eval_1_path = ctx.reports / "optimized_classification" / run_id_1 / "2021" / "30m" / "evaluation" / "evaluation.json"
    eval_2_path = ctx.reports / "optimized_classification" / run_id_2 / "2021" / "30m" / "evaluation" / "evaluation.json"
    with open(eval_1_path, "r", encoding="utf-8") as f1, open(eval_2_path, "r", encoding="utf-8") as f2:
        e1 = json.load(f1)
        e2 = json.load(f2)

    for ev1, ev2 in zip(e1["evaluations"], e2["evaluations"]):
        assert ev1["model_id"] == ev2["model_id"]
        assert ev1["oa"] == ev2["oa"]
        assert ev1["kappa"] == ev2["kappa"]
        assert ev1["confusion_matrix"] == ev2["confusion_matrix"]


def test_cli_argument_errors(tmp_path: Path) -> None:
    """测试命令行参数错误与非法网格时的异常退出。"""
    case_root = tmp_path / "err_case"
    ctx = make_case(case_root)
    cfg_path, env_path = _setup_test_env(ctx)

    base_args = [
        "--config", str(cfg_path),
        "--env-file", str(env_path),
        "--run-id", "test-err-r01",
        "--root-dir", str(ctx.root),
    ]

    # 缺少 --year 或 --resolution
    assert main(base_args + ["--stage", "prepare"]) == 1
    assert main(base_args + ["--stage", "classify", "--year", "2021"]) == 1
    assert main(base_args + ["--stage", "evaluate", "--resolution", "30"]) == 1

    # 不受支持的网格规格 (1992, 15)
    assert main(base_args + ["--stage", "prepare", "--year", "1992", "--resolution", "15"]) == 1
