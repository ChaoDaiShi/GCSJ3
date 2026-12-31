"""用空间折外预测学习对象分类器的组合权重，再按对象编号生成四波段概率图。"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import catboost
import joblib
import lightgbm
import numpy as np
import pandas as pd
import rasterio
import sklearn
from catboost import CatBoostClassifier
from lightgbm import LGBMClassifier
from sklearn.ensemble import RandomForestClassifier, StackingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedGroupKFold

from rs_urban.contracts import ProjectContext
from rs_urban.optimized_classification.contracts import (
    CLASS_ORDER,
    FEATURE_NAMES,
    FEATURE_SCHEMA_ID,
    Inputs,
    ObjectFiles,
    StackingFiles,
)

logger = logging.getLogger(__name__)


def _write_probabilities(segments: Path, ids: np.ndarray, probabilities: np.ndarray, output: Path) -> None:
    """分窗匹配对象编号和概率表，将同一对象的四类概率写给所属像元。未匹配位置保持缺测。"""
    # 排序对象编号的同时重排概率行，后续按编号查询时仍能找到同一对象的分数。
    order = np.argsort(ids)
    keys = ids[order]
    if len(keys) == 0 or keys[0] <= 0 or np.any(np.diff(keys) == 0):
        raise ValueError("对象特征表需要唯一的正整数 segment_id")
    values = probabilities[order].astype("float32")
    with rasterio.open(segments) as src:
        profile = dict(src.meta, count=len(CLASS_ORDER), dtype="float32", nodata=-9999.0,
                       tiled=True, blockxsize=256, blockysize=256, compress="deflate")
        with rasterio.open(output, "w", **profile) as dst:
            dst.descriptions = tuple(map(str, CLASS_ORDER))
            for _, window in dst.block_windows(1):
                segment = src.read(1, window=window)
                pos = np.minimum(np.searchsorted(keys, segment), len(keys) - 1)
                known = segment == keys[pos]
                block = np.full((len(CLASS_ORDER), *segment.shape), -9999, dtype="float32")
                block[:, known] = values[pos[known]].T
                dst.write(block, window=window)


def train_predict_stacking(
    ctx: ProjectContext,
    inputs: Inputs,
    objects: ObjectFiles,
    out_dir: Path,
) -> StackingFiles:
    """以 22 维对象均值训练随机森林、LightGBM 和 CatBoost，再由逻辑回归融合。
    objects.train_csv 提供地类与空间分组。每个训练对象只用未见过其所在组
    的模型生成元训练特征。全景预测使用重新拟合的三个基模型，按同一列序
    读取所有对象。返回序列化模型、训练记录和概率图的路径。
    """
    target_dir = Path(out_dir)
    if target_dir.name != "stacking":
        target_dir = target_dir / "stacking"
    target_dir.mkdir(parents=True, exist_ok=True)

    if not objects.train_csv.is_file():
        raise FileNotFoundError(f"Train objects CSV not found: {objects.train_csv}")
    if not objects.features_csv.is_file():
        raise FileNotFoundError(f"Object features CSV not found: {objects.features_csv}")
    if not objects.segments.is_file():
        raise FileNotFoundError(f"Segments raster not found: {objects.segments}")

    train_df = pd.read_csv(objects.train_csv)
    req_train_cols = ["segment_id", "group_id", "class_id", "valid_pixel_count"]
    for col in req_train_cols:
        if col not in train_df.columns:
            raise ValueError(f"Required column '{col}' missing from {objects.train_csv}")

    feature_cols = list(FEATURE_NAMES)
    for f_col in feature_cols:
        if f_col not in train_df.columns:
            raise ValueError(f"Feature column '{f_col}' missing from {objects.train_csv}")

    n_samples = len(train_df)
    if n_samples == 0:
        raise ValueError("Train objects table is empty.")

    y_train = train_df["class_id"].to_numpy(dtype=int)
    groups = train_df["group_id"].astype(str).to_numpy()
    # 地类是预测目标，空间组用于分折。分类器只接收训练表内约定的地表变量。
    X_train_df = train_df[feature_cols]

    present_classes = sorted(np.unique(y_train))
    missing_classes = set(CLASS_ORDER) - set(present_classes)
    if missing_classes:
        raise ValueError(
            f"Training objects missing required classes: {missing_classes}. Present: {present_classes}"
        )

    stacking_cfg: dict[str, Any] = ctx.config.get("stacking", {})
    n_splits = int(stacking_cfg.get("n_splits", 5))
    random_seed = int(stacking_cfg.get("random_seed", ctx.config.get("random_seed", 42)))

    # 在同一组不跨折的约束下尽量平衡地类比例，最终评价样本不参加分折。
    sgkf = StratifiedGroupKFold(n_splits=n_splits, shuffle=True, random_state=random_seed)
    splits = list(sgkf.split(X_train_df, y_train, groups))

    # 每行记录哪一折为它产生预测。折内训练时该行及其同组对象都被留出。
    validation_folds = np.full(n_samples, -1, dtype=int)
    fold_details: list[dict[str, Any]] = []

    for fold_idx, (train_idx, val_idx) in enumerate(splits):
        train_groups = set(groups[train_idx])
        val_groups = set(groups[val_idx])
        leakage = train_groups.intersection(val_groups)
        if leakage:
            raise ValueError(
                f"Fold {fold_idx} has group leakage between train and validation: {sorted(leakage)}"
            )

        fold_train_classes = set(y_train[train_idx])
        fold_missing_classes = set(CLASS_ORDER) - fold_train_classes
        if fold_missing_classes:
            raise ValueError(
                f"Fold {fold_idx} training partition missing required classes: {fold_missing_classes}"
            )

        fold_val_classes = set(y_train[val_idx])
        validation_folds[val_idx] = fold_idx

        fold_details.append({
            "fold": fold_idx,
            "train_samples": int(len(train_idx)),
            "val_samples": int(len(val_idx)),
            "train_groups": int(len(train_groups)),
            "val_groups": int(len(val_groups)),
            "train_classes": sorted(int(c) for c in fold_train_classes),
            "val_classes": sorted(int(c) for c in fold_val_classes),
        })

    if np.any(validation_folds == -1):
        raise ValueError("Not all training samples were assigned to a validation fold.")

    folds_path = target_dir / "folds.csv"
    folds_df = pd.DataFrame({
        "segment_id": train_df["segment_id"],
        "group_id": train_df["group_id"],
        "validation_fold": validation_folds,
    })
    folds_df.to_csv(folds_path, index=False)

    rf_cfg: dict[str, Any] = stacking_cfg.get("rf", {})
    lgb_cfg: dict[str, Any] = stacking_cfg.get("lightgbm", {})
    cat_cfg: dict[str, Any] = stacking_cfg.get("catboost", {})
    meta_cfg: dict[str, Any] = stacking_cfg.get("meta_learner", {})

    # 随机森林对样本和候选特征随机抽取，最后平均各树的类别概率。
    # 最大深度限制单树复杂度，balanced 按当前训练集的类别频数加权。
    rf_learner = RandomForestClassifier(
        n_estimators=int(rf_cfg.get("n_estimators", 300)),
        max_depth=int(rf_cfg.get("max_depth", 18)),
        class_weight=rf_cfg.get("class_weight", "balanced"),
        random_state=int(rf_cfg.get("random_state", random_seed)),
        n_jobs=-1,
    )

    # LightGBM 将特征分箱，优先分裂预期增益大的叶子。
    # num_leaves 限制叶数，learning_rate 缩放每轮新增树的贡献。
    lgb_learner = LGBMClassifier(
        n_estimators=int(lgb_cfg.get("n_estimators", 300)),
        learning_rate=float(lgb_cfg.get("learning_rate", 0.05)),
        num_leaves=int(lgb_cfg.get("num_leaves", 31)),
        random_state=int(lgb_cfg.get("random_state", random_seed)),
        verbose=int(lgb_cfg.get("verbose", -1)),
        n_jobs=-1,
    )

    # CatBoost 在相同的数值特征上训练。默认对称树在同一层共享分裂规则。
    # depth 控制树深，iterations 控制提升轮数，两者分别限制结构与迭代规模。
    cat_learner = CatBoostClassifier(
        iterations=int(cat_cfg.get("iterations", 300)),
        depth=int(cat_cfg.get("depth", 6)),
        learning_rate=float(cat_cfg.get("learning_rate", 0.06)),
        random_seed=int(cat_cfg.get("random_seed", random_seed)),
        verbose=bool(cat_cfg.get("verbose", False)),
        thread_count=-1,
    )

    # 逻辑回归为每个目标地类学习组合系数。C 越小，系数受到的正则化约束越强。
    meta_learner = LogisticRegression(
        C=float(meta_cfg.get("c", 1.0)),
        max_iter=int(meta_cfg.get("max_iter", 500)),
        random_state=int(meta_cfg.get("random_state", random_seed)),
    )

    stack_method = str(stacking_cfg.get("stack_method", "predict_proba"))
    passthrough = bool(stacking_cfg.get("passthrough", False))

    # 每个基模型给出四列折外概率。当前关闭 passthrough，融合器只看这 12 列。
    stacking_clf = StackingClassifier(
        estimators=[
            ("rf", rf_learner),
            ("lightgbm", lgb_learner),
            ("catboost", cat_learner),
        ],
        final_estimator=meta_learner,
        cv=splits,
        stack_method=stack_method,
        passthrough=passthrough,
        n_jobs=1,
    )

    # fit 用各折预测训练元模型，还会用全部训练对象拟合制图用的三个基分类器。
    stacking_clf.fit(X_train_df, y_train)
    if not np.array_equal(stacking_clf.classes_, np.array(CLASS_ORDER)):
        raise ValueError(
            f"StackingClassifier fitted classes {stacking_clf.classes_} does not match CLASS_ORDER {CLASS_ORDER}"
        )

    all_features_df = pd.read_csv(objects.features_csv)
    if "segment_id" not in all_features_df.columns:
        raise ValueError(f"Column 'segment_id' missing from {objects.features_csv}")
    for f_col in feature_cols:
        if f_col not in all_features_df.columns:
            raise ValueError(f"Feature column '{f_col}' missing from {objects.features_csv}")

    X_all_df = all_features_df[feature_cols]
    # 全景表包含未标注对象。每行返回四个类别分数，稍后按对象编号映射回像元。
    probs_all = stacking_clf.predict_proba(X_all_df)

    if probs_all.shape[1] != len(CLASS_ORDER):
        raise ValueError(
            f"Predicted probability columns count {probs_all.shape[1]} != {len(CLASS_ORDER)}"
        )
    if not np.allclose(probs_all.sum(axis=1), 1.0, atol=1e-4):
        raise ValueError("Predicted probabilities across classes do not sum to 1.0.")

    prob_path = target_dir / "probabilities.tif"
    _write_probabilities(objects.segments, all_features_df["segment_id"].to_numpy(dtype=int),
                         probs_all, prob_path)

    model_path = target_dir / "model.joblib"
    joblib.dump(stacking_clf, model_path)

    metadata_path = target_dir / "model.json"
    metadata_content = {
        "model_id": str(stacking_cfg.get("model_id", "obia_stacking")),
        "year": int(inputs.key.year),
        "resolution_m": int(inputs.key.resolution_m),
        "feature_schema_id": str(ctx.config.get("feature_schema_id", FEATURE_SCHEMA_ID)),
        "feature_names": list(FEATURE_NAMES),
        "class_order": list(CLASS_ORDER),
        "sample_version": str(ctx.config.get("sample_version", "v1")),
        "split_id": str(ctx.config.get("split_id", "spatial_stratified_v1")),
        "method_revision": str(ctx.config.get("method_revision", "xindu_opt_v1.0")),
        "seed": random_seed,
        "parameters": {
            "n_splits": n_splits,
            "stack_method": stack_method,
            "passthrough": passthrough,
            "rf": rf_cfg,
            "lightgbm": lgb_cfg,
            "catboost": cat_cfg,
            "meta_learner": meta_cfg,
        },
        "library_versions": {
            "scikit-learn": sklearn.__version__,
            "lightgbm": lightgbm.__version__,
            "catboost": catboost.__version__,
            "joblib": joblib.__version__,
            "numpy": np.__version__,
            "pandas": pd.__version__,
            "rasterio": rasterio.__version__,
        },
        "folds": fold_details,
        "train_object_count": int(n_samples),
        "total_object_count": int(len(all_features_df)),
    }

    with open(metadata_path, "w", encoding="utf-8") as f:
        json.dump(metadata_content, f, indent=2, ensure_ascii=False)

    return StackingFiles(
        model=model_path,
        metadata=metadata_path,
        probabilities=prob_path,
    )
