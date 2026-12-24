"""新都区四类优化遥感分类命令行入口与阶段调度模块 (__main__.py)。

依据 2026-11-10 优化分类并发开发计划 (C10 阶段命令与测试闭环 & C11 运行清单交付)：
1. 实现 main(argv: list[str] | None = None) -> int：
   - 命令行参数：
     - --config（默认 configs/optimized_classification.toml）
     - --env-file（默认 .env）
     - --run-id（必需）
     - --stage（支持 freeze-split, prepare, classify, evaluate, export, all）
     - --year（可选，int，1992 或 2021）
     - --resolution（可选，int，30 或 15）
2. 各阶段调度逻辑：
   - freeze-split: 调用 C03 freeze_split(ctx, run_id)，生成 split.json；
   - prepare: 根据 --year 和 --resolution 构造 GridKey，调用 C02 load_inputs，调用 C03 build_pixel_samples；
   - classify: 根据 --year 和 --resolution 构造 GridKey，调用 C02 load_inputs；定位 SampleFiles；
     若为 30m 网格调用 C05 train_predict_baselines；调用 C04 build_objects；调用 C06 train_predict_stacking；
     调用 C07 refine_classification；
   - evaluate: 根据 --year 和 --resolution 构造 GridKey，收集分类产物映射 maps，读取 holdout_pixels.csv，
     调用 C08 evaluate_grid；
   - export: 读取 run-manifest.json 的 checks 或汇总 evaluation.json，提取 approved_keys，
     调用 C09 export_classification(ctx, run_id, approved_keys)；
   - all: 顺序执行 freeze-split，对三个支持网格 (1992,30), (2021,30), (2021,15) 分别执行
     prepare, classify, evaluate，生成 run-manifest.json，最后执行 export。
3. 运行清单生成逻辑 (C11):
   在 reports/optimized_classification/{run_id}/run-manifest.json 构建完整运行审计清单：
   包含 run_id, code_revision, method_revision, sample_version, split_id, inputs, commands, artifacts, checks。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from rs_urban.config import DEFAULT_ENV_VARS, load_context
from rs_urban.contracts import ProjectContext
from rs_urban.optimized_classification.baselines import train_predict_baselines
from rs_urban.optimized_classification.contracts import (
    GridKey,
    Inputs,
    SampleFiles,
    probe_densecrf,
)
from rs_urban.optimized_classification.evaluation import evaluate_grid
from rs_urban.optimized_classification.export import export_classification
from rs_urban.optimized_classification.inputs import load_inputs
from rs_urban.optimized_classification.objects import build_objects
from rs_urban.optimized_classification.postprocess import refine_classification
from rs_urban.optimized_classification.samples import (
    build_pixel_samples,
    freeze_split,
)
from rs_urban.optimized_classification.stacking import train_predict_stacking


# 支持的标准网格规格列表
SUPPORTED_GRID_KEYS: tuple[GridKey, ...] = (
    GridKey(1992, 30),
    GridKey(2021, 30),
    GridKey(2021, 15),
)


def _compute_sha256(file_path: Path) -> str:
    """计算指定文件的 SHA-256 哈希十六进制字符串。"""
    hasher = hashlib.sha256()
    with open(file_path, "rb") as f:
        while chunk := f.read(65536):
            hasher.update(chunk)
    return hasher.hexdigest()


def _get_code_revision(repo_root: Path) -> str:
    """尝试获取当前代码仓库 Git HEAD 提交哈希，若不可用则返回 unknown。"""
    try:
        res = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=repo_root,
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode == 0 and res.stdout.strip():
            return res.stdout.strip()
    except Exception:
        pass
    return "unknown"


def _rel_path(path: Path, base: Path) -> str:
    """将绝对路径转换为相对于 base 的 POSIX 相对路径；若不在 base 下则返回 POSIX 字符串。"""
    try:
        return path.resolve().relative_to(base.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def _collect_inputs(ctx: ProjectContext) -> list[dict[str, Any]]:
    """收集本批次依赖的所有网格及公共输入文件信息清单。"""
    input_items: list[dict[str, Any]] = []

    # 1. 逐网格规格特征及元数据
    for key in SUPPORTED_GRID_KEYS:
        year, res = key.year, key.resolution_m
        p_dir = ctx.data / "processed" / "optimized_classification" / str(year) / f"{res}m"
        grid_file = ctx.data / "processed" / "optimized_classification" / "grids" / f"grid_{res}m.json"
        feat_file = p_dir / "features.tif"
        mask_file = p_dir / "valid_features.tif"
        meta_file = p_dir / "features.json"

        input_items.append({
            "year": year,
            "resolution_m": res,
            "grid_id": f"grid_{res}m",
            "grid_spec_path": _rel_path(grid_file, ctx.root),
            "features_path": _rel_path(feat_file, ctx.root),
            "valid_mask_path": _rel_path(mask_file, ctx.root),
            "metadata_path": _rel_path(meta_file, ctx.root),
            "ready": feat_file.is_file() and mask_file.is_file() and meta_file.is_file(),
        })

    # 2. 公共图层与参考数据
    common_dir = ctx.data / "processed" / "optimized_classification" / "common"
    ref_dir = ctx.data / "processed" / "optimized_classification" / "reference"
    bound_file = ctx.data / "processed" / "optimized_classification" / "boundaries" / "xindu_2021.gpkg"
    labels_1992 = ctx.data / "samples" / "optimized_classification" / "1992" / "labels.gpkg"
    labels_2021 = ctx.data / "samples" / "optimized_classification" / "2021" / "labels.gpkg"

    input_items.append({
        "type": "common_references",
        "boundaries": _rel_path(bound_file, ctx.root),
        "boundaries_ready": bound_file.is_file(),
        "rrn_1992_30m": _rel_path(common_dir / "rrn_1992_30m.tif", ctx.root),
        "rrn_2021_30m": _rel_path(common_dir / "rrn_2021_30m.tif", ctx.root),
        "valid_rrn_30m": _rel_path(common_dir / "valid_rrn_30m.tif", ctx.root),
        "clcd_1992_30m": _rel_path(ref_dir / "clcd_1992_30m.tif", ctx.root),
        "clcd_1992_mapping": _rel_path(ref_dir / "clcd_1992_mapping.json", ctx.root),
        "labels_1992": _rel_path(labels_1992, ctx.root),
        "labels_2021": _rel_path(labels_2021, ctx.root),
    })

    return input_items


def _collect_artifacts(ctx: ProjectContext, run_id: str) -> list[dict[str, Any]]:
    """递归收集本批次 outputs 与 reports 目录下的产物文件并计算 SHA-256。"""
    manifest_rel = f"optimized_classification/{run_id}/run-manifest.json"
    artifacts: list[dict[str, Any]] = []

    search_dirs = [
        ctx.outputs / "optimized_classification" / run_id,
        ctx.reports / "optimized_classification" / run_id,
    ]

    for base_dir in search_dirs:
        if not base_dir.is_dir():
            continue
        for root_p, _, files in os.walk(base_dir):
            for fname in files:
                fpath = Path(root_p) / fname
                if not fpath.is_file():
                    continue
                rel_p = _rel_path(fpath, ctx.root)
                # 排除清单自身避免哈希自循环
                if rel_p.endswith(manifest_rel) or fname == "run-manifest.json":
                    continue
                size_b = fpath.stat().st_size
                sha = _compute_sha256(fpath)
                artifacts.append({
                    "path": rel_p,
                    "size_bytes": size_b,
                    "sha256": sha,
                })

    artifacts.sort(key=lambda x: x["path"])
    return artifacts


def _evaluate_checks(ctx: ProjectContext, run_id: str) -> list[dict[str, Any]]:
    """核对三个目标网格的输入、环境与独立评价状态，出具准入判定检查项。"""
    checks: list[dict[str, Any]] = []

    # 1. 探针核验运行环境
    probe = probe_densecrf()
    env_blocked = probe.get("status") == "blocked_environment"

    for key in SUPPORTED_GRID_KEYS:
        year, res = key.year, key.resolution_m
        evidence_rel = f"optimized_classification/{run_id}/{year}/{res}m/evaluation/evaluation.json"
        eval_file = ctx.reports / "optimized_classification" / run_id / str(year) / f"{res}m" / "evaluation" / "evaluation.json"

        p_dir = ctx.data / "processed" / "optimized_classification" / str(year) / f"{res}m"
        feat_path = p_dir / "features.tif"
        mask_path = p_dir / "valid_features.tif"

        if eval_file.is_file():
            try:
                with open(eval_file, "r", encoding="utf-8") as f:
                    eval_data = json.load(f)
                eval_list = eval_data.get("evaluations", [])
                obia_eval = next((e for e in eval_list if e.get("model_id") == "obia_stacking"), None)
                if obia_eval is None or obia_eval.get("meets_minimum") is None:
                    status = "incomplete_evaluation"
                    oa = obia_eval.get("oa") if obia_eval else None
                    target_met = None
                elif obia_eval.get("meets_minimum") is True:
                    status = "passed"
                    oa = obia_eval.get("oa")
                    target_met = obia_eval.get("meets_target")
                else:
                    status = "below_minimum"
                    oa = obia_eval.get("oa")
                    target_met = obia_eval.get("meets_target")
            except Exception:
                status = "incomplete_evaluation"
                oa = None
                target_met = None
        elif not (feat_path.is_file() and mask_path.is_file()):
            status = "blocked_missing_input"
            oa = None
            target_met = None
        elif env_blocked:
            status = "blocked_environment"
            oa = None
            target_met = None
        else:
            status = "incomplete_evaluation"
            oa = None
            target_met = None

        checks.append({
            "year": year,
            "resolution_m": res,
            "status": status,
            "evidence_path": evidence_rel,
            "oa": oa,
            "target_met": target_met,
        })

    return checks


def build_or_update_manifest(
    ctx: ProjectContext,
    run_id: str,
    new_commands: list[dict[str, Any]] | None = None,
) -> Path:
    """构建或递增更新批次运行清单 run-manifest.json。

    Args:
        ctx: 项目运行上下文。
        run_id: 当前批次运行标识。
        new_commands: 本次执行追加的阶段命令记录列表。

    Returns:
        Path: 输出的 run-manifest.json 绝对路径。
    """
    manifest_path = ctx.reports / "optimized_classification" / run_id / "run-manifest.json"
    existing_commands: list[dict[str, Any]] = []

    if manifest_path.is_file():
        try:
            with open(manifest_path, "r", encoding="utf-8") as f:
                prev_manifest = json.load(f)
                existing_commands = prev_manifest.get("commands", [])
        except Exception:
            existing_commands = []

    if new_commands:
        existing_commands.extend(new_commands)

    # 读取划分版本与 ID
    split_file = ctx.reports / "optimized_classification" / run_id / "samples" / "split.json"
    split_id = "spatial_stratified_v1"
    sample_version = "v1"
    if split_file.is_file():
        try:
            with open(split_file, "r", encoding="utf-8") as f:
                s_data = json.load(f)
                split_id = s_data.get("split_id", split_id)
                sample_version = s_data.get("sample_version", sample_version)
        except Exception:
            pass

    cfg = ctx.config if isinstance(ctx.config, dict) else {}
    method_revision = cfg.get("method_revision", "xindu_opt_v1.0")
    if sample_version == "v1":
        sample_version = cfg.get("sample_version", cfg.get("sampling", {}).get("sample_version", "v1"))

    code_revision = _get_code_revision(ctx.root)
    inputs_info = _collect_inputs(ctx)
    checks_info = _evaluate_checks(ctx, run_id)
    artifacts_info = _collect_artifacts(ctx, run_id)

    manifest_data = {
        # run_id 标识批次，code_revision 指向代码版本，method_revision 记录算法方案版本。
        # sample_version 与 split_id 确定实际的样本版本和空间划分。
        "run_id": run_id,
        "code_revision": code_revision,
        "method_revision": method_revision,
        "sample_version": sample_version,
        "split_id": split_id,
        # inputs 与 artifacts 记录输入和成果，commands 保留各阶段运行记录，checks 保存审核状态。
        "inputs": inputs_info,
        "commands": existing_commands,
        "artifacts": artifacts_info,
        "checks": checks_info,
    }

    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest_data, f, indent=2, ensure_ascii=False)

    return manifest_path


def execute_freeze_split(ctx: ProjectContext, run_id: str) -> Path:
    """执行阶段 freeze-split：冻结空间样本划分。"""
    split_path = freeze_split(ctx=ctx, run_id=run_id)
    print(f"[freeze-split] Split successfully frozen: {split_path}")
    return split_path


def execute_prepare(ctx: ProjectContext, run_id: str, key: GridKey) -> SampleFiles:
    """执行阶段 prepare：接入网格输入并提取像元级样本与留出掩膜。"""
    inputs = load_inputs(ctx, key)
    split_path = ctx.reports / "optimized_classification" / run_id / "samples" / "split.json"
    if not split_path.is_file():
        raise FileNotFoundError(
            f"Split file not found: {split_path}. Please execute stage 'freeze-split' first."
        )

    sample_files = build_pixel_samples(ctx, run_id, inputs, split_path)
    print(f"[prepare] Samples successfully prepared for {key}:")
    print(f"  Train pixels CSV: {sample_files.train_csv}")
    print(f"  Holdout mask TIF: {sample_files.holdout_mask}")
    return sample_files


def execute_classify(ctx: ProjectContext, run_id: str, key: GridKey) -> Path:
    """执行阶段 classify：多模型对照基线训练、SLIC 对象建模、Stacking 集成与 DenseCRF 精化。"""
    inputs = load_inputs(ctx, key)
    # ctx 提供目录和参数，run_id 决定成果归属，key 确定本次处理的年份与像元边长。
    year, res = key.year, key.resolution_m

    train_csv = (
        ctx.outputs
        / "optimized_classification"
        / run_id
        / str(year)
        / f"{res}m"
        / "samples"
        / "train_pixels.csv"
    )
    holdout_mask = (
        ctx.outputs
        / "optimized_classification"
        / run_id
        / str(year)
        / f"{res}m"
        / "samples"
        / "holdout_mask.tif"
    )

    if not train_csv.is_file() or not holdout_mask.is_file():
        raise FileNotFoundError(
            f"Prepared samples not found for {key} at {train_csv.parent}. Please execute stage 'prepare' first."
        )

    samples = SampleFiles(train_csv=train_csv, holdout_mask=holdout_mask)
    grid_out_dir = ctx.outputs / "optimized_classification" / run_id / str(year) / f"{res}m"

    # 若为 30m 网格，执行 SVM 与 RF 两个像元级对照模型
    if res == 30:
        print(f"[classify] Training pixel baselines for {key}...")
        baselines = train_predict_baselines(ctx, inputs, samples, grid_out_dir)
        print(f"[classify] Baseline models complete: {list(baselines.keys())}")

    # SLIC 超像素分割与对象特征构建
    # objects 包含像元到对象的映射、全区对象特征和通过留出隔离的训练对象。
    print(f"[classify] Building SLIC objects and features for {key}...")
    objects = build_objects(ctx, inputs, samples, grid_out_dir)

    # Stacking 集成学习
    # stacking 保存基模型与元模型以及按类别顺序回填的四波段概率栅格。
    print(f"[classify] Training Stacking classifier for {key}...")
    stacking = train_predict_stacking(ctx, inputs, objects, grid_out_dir)

    # DenseCRF 空间-光谱条件随机场后处理精化
    # 最终图供独立留出评价，两期 30 m 最终图还会用于共同有效范围内的扩张量算。
    print(f"[classify] Applying DenseCRF spatial-spectral refinement for {key}...")
    final_tif = refine_classification(ctx, inputs, stacking, grid_out_dir)

    print(f"[classify] Classification pipeline finished for {key}. Final map: {final_tif}")
    return final_tif


def execute_evaluate(ctx: ProjectContext, run_id: str, key: GridKey) -> Path:
    """执行阶段 evaluate：读取独立留出验证集并出具四分类精度报告。"""
    year, res = key.year, key.resolution_m
    final_tif = (
        ctx.outputs
        / "optimized_classification"
        / run_id
        / str(year)
        / f"{res}m"
        / "final"
        / f"lulc_{year}_{res}m.tif"
    )
    if not final_tif.is_file():
        raise FileNotFoundError(
            f"Final classification map for {key} not found: {final_tif}. Please execute stage 'classify' first."
        )

    if res == 30:
        svm_tif = (
            ctx.outputs
            / "optimized_classification"
            / run_id
            / str(year)
            / f"{res}m"
            / "baselines"
            / "svm_6band.tif"
        )
        rf_tif = (
            ctx.outputs
            / "optimized_classification"
            / run_id
            / str(year)
            / f"{res}m"
            / "baselines"
            / "rf_indices.tif"
        )
        if not svm_tif.is_file() or not rf_tif.is_file():
            raise FileNotFoundError(
                f"Baseline rasters for {key} not found in baselines/. Please execute stage 'classify' first."
            )
        maps = {
            "svm_6band": svm_tif,
            "rf_indices": rf_tif,
            "obia_stacking": final_tif,
        }
    else:
        maps = {
            "obia_stacking": final_tif,
        }

    holdout_csv = (
        ctx.reports
        / "optimized_classification"
        / run_id
        / str(year)
        / f"{res}m"
        / "holdout"
        / "holdout_pixels.csv"
    )
    if not holdout_csv.is_file():
        raise FileNotFoundError(
            f"Holdout pixels CSV not found: {holdout_csv}. Please execute stage 'prepare' first."
        )

    eval_out_dir = ctx.reports / "optimized_classification" / run_id / str(year) / f"{res}m" / "evaluation"
    eval_json = evaluate_grid(ctx, key, maps, holdout_csv, eval_out_dir)
    print(f"[evaluate] Evaluation complete for {key}: {eval_json}")
    return eval_json


def execute_export(ctx: ProjectContext, run_id: str) -> Path:
    """执行阶段 export：读取核准网格并导出成果压缩包、地图图层与发布索引。"""
    # 优先从已有的 run-manifest.json 中提取 passed 网格
    manifest_path = ctx.reports / "optimized_classification" / run_id / "run-manifest.json"
    approved_keys: list[GridKey] = []

    if manifest_path.is_file():
        try:
            with open(manifest_path, "r", encoding="utf-8") as f:
                m_data = json.load(f)
            for c in m_data.get("checks", []):
                if c.get("status") == "passed":
                    approved_keys.append(GridKey(int(c["year"]), int(c["resolution_m"])))
        except Exception:
            approved_keys = []

    # 若未找到签认记录则直接核查各网格 evaluation.json
    if not approved_keys:
        for k in SUPPORTED_GRID_KEYS:
            eval_p = (
                ctx.reports
                / "optimized_classification"
                / run_id
                / str(k.year)
                / f"{k.resolution_m}m"
                / "evaluation"
                / "evaluation.json"
            )
            if eval_p.is_file():
                try:
                    with open(eval_p, "r", encoding="utf-8") as f:
                        e_data = json.load(f)
                    for ev in e_data.get("evaluations", []):
                        if ev.get("model_id") == "obia_stacking" and ev.get("meets_minimum") is True:
                            approved_keys.append(k)
                            break
                except Exception:
                    pass

    print(f"[export] Exporting classification deliverables for approved keys: {approved_keys}")
    index_path = export_classification(ctx, run_id, approved_keys)
    print(f"[export] Export completed successfully. Index: {index_path}")
    return index_path


def main(argv: list[str] | None = None) -> int:
    """优化分类命令行分阶段调度主入口。

    Args:
        argv (list[str] | None, optional): 显式传入的命令行参数列表。若为 None 则使用 sys.argv[1:]。

    Returns:
        int: 执行退出状态码。成功返回 0，失败返回非零。
    """
    parser = argparse.ArgumentParser(
        description="新都区优化版四类遥感土地利用/覆盖分类流水线阶段调度与闭环工具。"
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=Path("configs/optimized_classification.toml"),
        help="优化分类 TOML 配置文件路径 (默认: configs/optimized_classification.toml)",
    )
    parser.add_argument(
        "--env-file",
        type=Path,
        default=Path(".env"),
        help="环境变量配置文件路径 (默认: .env)",
    )
    parser.add_argument(
        "--run-id",
        type=str,
        required=True,
        help="本批次运行唯一标识符 (如 xindu-classification-20261110-r01)",
    )
    parser.add_argument(
        "--stage",
        type=str,
        required=True,
        choices=["freeze-split", "prepare", "classify", "evaluate", "export", "all"],
        help="待执行的流水线阶段 (freeze-split, prepare, classify, evaluate, export, all)",
    )
    parser.add_argument(
        "--year",
        type=int,
        default=None,
        choices=[1992, 2021],
        help="目标年份 (1992 或 2021，prepare/classify/evaluate 阶段必需)",
    )
    parser.add_argument(
        "--resolution",
        type=int,
        default=None,
        choices=[30, 15],
        help="空间分辨率 (米，30 或 15，prepare/classify/evaluate 阶段必需)",
    )
    parser.add_argument(
        "--root-dir",
        type=Path,
        default=None,
        help="项目根路径 (可选，默认根据配置文件自动推断)",
    )

    args = parser.parse_args(argv)
    run_id: str = args.run_id
    stage: str = args.stage

    # 1. 阶段参数前置核验
    if stage in ("prepare", "classify", "evaluate"):
        if args.year is None or args.resolution is None:
            print(
                f"Error: Stage '{stage}' requires both --year and --resolution.",
                file=sys.stderr,
            )
            return 1
        try:
            GridKey(args.year, args.resolution)
        except ValueError as err:
            print(f"Error: Invalid GridKey: {err}", file=sys.stderr)
            return 1

    # 2. 定位项目根目录并加载上下文
    root_dir = args.root_dir
    config_path = args.config
    if root_dir is None and config_path.is_absolute():
        cand = config_path.parent.parent
        if (cand / "data").exists() or (cand / "configs").exists():
            root_dir = cand

    # 若指定了存在的 env-file，显式同步至进程环境变量以防旧变量残留污染
    env_file = args.env_file
    if not env_file.is_absolute() and root_dir is not None:
        env_file = root_dir / env_file

    if env_file.exists():
        from dotenv import dotenv_values
        parsed_env = dotenv_values(env_file)
        for k, v in parsed_env.items():
            if v is not None and k in DEFAULT_ENV_VARS:
                os.environ[k] = v

    try:
        ctx = load_context(config_path=config_path, env_file=env_file, root_dir=root_dir)
    except Exception as exc:
        print(f"Error loading project context: {exc}", file=sys.stderr)
        return 1

    start_iso = datetime.now(timezone.utc).isoformat()
    command_str = (
        f"python -m rs_urban.optimized_classification {' '.join(argv)}"
        if argv is not None
        else f"python -m rs_urban.optimized_classification {' '.join(sys.argv[1:])}"
    )

    # 3. 阶段分发调度
    try:
        if stage == "freeze-split":
            execute_freeze_split(ctx, run_id)
            build_or_update_manifest(ctx, run_id)

        elif stage == "prepare":
            target_key = GridKey(args.year, args.resolution)
            execute_prepare(ctx, run_id, target_key)
            build_or_update_manifest(ctx, run_id)

        elif stage == "classify":
            target_key = GridKey(args.year, args.resolution)
            execute_classify(ctx, run_id, target_key)
            build_or_update_manifest(ctx, run_id)

        elif stage == "evaluate":
            target_key = GridKey(args.year, args.resolution)
            execute_evaluate(ctx, run_id, target_key)
            build_or_update_manifest(ctx, run_id)

        elif stage == "export":
            # 先构建一次清单以确保 checks 最新
            build_or_update_manifest(ctx, run_id)
            execute_export(ctx, run_id)
            # 导出完成后补录产物证据
            build_or_update_manifest(ctx, run_id)

        elif stage == "all":
            print(f"[all] Starting end-to-end execution for run: {run_id}")
            # 3.1 冻结划分
            execute_freeze_split(ctx, run_id)

            # 3.2 遍历三个网格执行准备、分类与独立评价
            for key in SUPPORTED_GRID_KEYS:
                print(f"\n--- Running grid: {key} ---")
                execute_prepare(ctx, run_id, key)
                execute_classify(ctx, run_id, key)
                execute_evaluate(ctx, run_id, key)

            # 3.3 汇总清单并核验准入状态
            manifest_p = build_or_update_manifest(ctx, run_id)
            print(f"[all] Generated run manifest: {manifest_p}")

            # 3.4 导出发布成果
            execute_export(ctx, run_id)

            # 3.5 补录发布产物
            build_or_update_manifest(ctx, run_id)
            print(f"[all] All stages successfully finished for run: {run_id}")

        end_iso = datetime.now(timezone.utc).isoformat()
        cmd_record = {
            "command": command_str,
            "stage": stage,
            "start_time": start_iso,
            "end_time": end_iso,
            "exit_code": 0,
            "log_path": None,
        }
        build_or_update_manifest(ctx, run_id, new_commands=[cmd_record])
        return 0

    except Exception as exc:
        end_iso = datetime.now(timezone.utc).isoformat()
        traceback.print_exc()
        print(f"Error during stage '{stage}': {exc}", file=sys.stderr)
        cmd_record = {
            "command": command_str,
            "stage": stage,
            "start_time": start_iso,
            "end_time": end_iso,
            "exit_code": 1,
            "log_path": None,
        }
        try:
            build_or_update_manifest(ctx, run_id, new_commands=[cmd_record])
        except Exception:
            pass
        return 1


if __name__ == "__main__":
    sys.exit(main())
