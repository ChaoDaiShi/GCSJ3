"""阶段 C06: 基于对象的四分类 Stacking 集成学习与概率图回填模块。

采用 StratifiedGroupKFold 显式生成物化分组折索引 (folds.csv)，构建由随机森林、LightGBM、
CatBoost 作为基学习器与逻辑回归作为元模型的 Stacking 分类器，在对象级拟合后推断全区
有效对象 (object_features.csv) 四类后验概率，并回填至 SLIC 超像素像元网格生成 Float32
四波段概率栅格 (probabilities.tif)。
"""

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
    """按 256×256 窗口回填，内存占用与对象数和窗口大小有关，与最大对象编号无关。"""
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
    """训练分组折外 Stacking 集成模型并回填四类像元概率栅格。

    Args:
        ctx: 项目全局运行上下文 (ProjectContext)。
        inputs: C02 阶段标准特征接入产物 (Inputs)。
        objects: C04 阶段超像素分割与对象建模产物 (ObjectFiles)。
        out_dir: 模型与概率成果输出目录 (若未以 stacking 结尾将自动创建 stacking 子目录)。

    Returns:
        StackingFiles: 包含持久化模型 (model.joblib)、元数据 (model.json)
            与四波段概率栅格 (probabilities.tif) 的容器对象。

    Raises:
        FileNotFoundError: 当输入的对象特征表或分割栅格不存在时。
        ValueError: 当训练表缺失四类、分组存在交叉泄露或列格式不符时。
    """
    target_dir = Path(out_dir)
    if target_dir.name != "stacking":
        target_dir = target_dir / "stacking"
    target_dir.mkdir(parents=True, exist_ok=True)

    # 1. 检验输入文件存在性
    if not objects.train_csv.is_file():
        raise FileNotFoundError(f"Train objects CSV not found: {objects.train_csv}")
    if not objects.features_csv.is_file():
        raise FileNotFoundError(f"Object features CSV not found: {objects.features_csv}")
    if not objects.segments.is_file():
        raise FileNotFoundError(f"Segments raster not found: {objects.segments}")

    train_df = pd.read_csv(objects.train_csv)
    # segment_id 是超像素编号，group_id 是空间组号，class_id 是四类标签。
    # valid_pixel_count 说明对象大小。模型输入只取 feature_cols 中的 22 个均值字段。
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

    # 2. 提取训练样本与地块分组标签
    # X_train_df 每行是一个 SLIC 对象，每列是该对象内有效像元的某项特征均值。
    # y_train 是地类真值，groups 只用于空间分折，两者都不作为特征输入。
    y_train = train_df["class_id"].to_numpy(dtype=int)
    groups = train_df["group_id"].astype(str).to_numpy()
    X_train_df = train_df[feature_cols]

    # 核验训练样本中四类齐全
    present_classes = sorted(np.unique(y_train))
    missing_classes = set(CLASS_ORDER) - set(present_classes)
    if missing_classes:
        raise ValueError(
            f"Training objects missing required classes: {missing_classes}. Present: {present_classes}"
        )

    # 3. 读取配置参数并构建 StratifiedGroupKFold
    stacking_cfg: dict[str, Any] = ctx.config.get("stacking", {})
    n_splits = int(stacking_cfg.get("n_splits", 5))
    random_seed = int(stacking_cfg.get("random_seed", ctx.config.get("random_seed", 42)))

    # 按空间组划分折；shuffle 打乱分组分配时的顺序，random_seed 用于复现分折。
    sgkf = StratifiedGroupKFold(n_splits=n_splits, shuffle=True, random_state=random_seed)
    splits = list(sgkf.split(X_train_df, y_train, groups))
    # splits 保存训练对象内部的训练/验证行下标，不含最终精度评价用的外部留出样本。
    # 分层尽量平衡类别，分组要求每个空间组完整进入同一验证折。

    # 显式生成物化折索引并严格校验隔离性与四类覆盖
    validation_folds = np.full(n_samples, -1, dtype=int)
    fold_details: list[dict[str, Any]] = []

    for fold_idx, (train_idx, val_idx) in enumerate(splits):
        # 对象在 validation_fold 指定的折获得折外预测，生成预测的基模型未拟合该对象所在组。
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

    # 保存物化折索引表 folds.csv (segment_id, group_id, validation_fold)
    folds_path = target_dir / "folds.csv"
    folds_df = pd.DataFrame({
        "segment_id": train_df["segment_id"],
        "group_id": train_df["group_id"],
        "validation_fold": validation_folds,
    })
    folds_df.to_csv(folds_path, index=False)

    # 4. 构建 StackingClassifier
    rf_cfg: dict[str, Any] = stacking_cfg.get("rf", {})
    lgb_cfg: dict[str, Any] = stacking_cfg.get("lightgbm", {})
    cat_cfg: dict[str, Any] = stacking_cfg.get("catboost", {})
    meta_cfg: dict[str, Any] = stacking_cfg.get("meta_learner", {})

    # 基模型 1：各树用有放回抽样的数据独立学习，每次分裂只比较随机选出的一部分特征。
    # 预测时平均各树的四类概率，减少单棵树的波动。
    rf_learner = RandomForestClassifier(
        n_estimators=int(rf_cfg.get("n_estimators", 300)),  # 森林的树数。
        max_depth=int(rf_cfg.get("max_depth", 18)),  # 单棵树允许的最大深度。
        class_weight=rf_cfg.get("class_weight", "balanced"),  # balanced 按类别频率的倒数加权，让较少见的类别在训练中有更高权重。
        random_state=int(rf_cfg.get("random_state", random_seed)),  # 固定重采样与随机特征选择。
        n_jobs=-1,  # -1 使用所有可用 CPU 并行拟合和预测。
    )

    # 基模型 2：根据当前预测的损失梯度逐轮加树，优先分裂预计最能降低损失的叶子。
    # 连续特征先分箱，再从分箱边界中寻找合适的分裂阈值。
    lgb_learner = LGBMClassifier(
        n_estimators=int(lgb_cfg.get("n_estimators", 300)),  # 提升轮数；四分类时每轮为每个类别建树。
        learning_rate=float(lgb_cfg.get("learning_rate", 0.05)),  # 控制每轮新树修正预测的幅度。
        num_leaves=int(lgb_cfg.get("num_leaves", 31)),  # 每棵树的叶子数上限；越大通常越能拟合细节。
        random_state=int(lgb_cfg.get("random_state", random_seed)),  # 用于复现 LightGBM 的随机过程。
        verbose=int(lgb_cfg.get("verbose", -1)),  # 日志级别；-1 抑制常规训练日志。
        n_jobs=-1,  # 使用所有可用 CPU 线程。
    )

    # 基模型 3：同样逐轮加树，默认使用对称树，同一棵树同一深度共用一个分裂条件。
    # 此处输入都是数值特征，没有设置 cat_features，也没有指定 boosting_type。
    cat_learner = CatBoostClassifier(
        iterations=int(cat_cfg.get("iterations", 300)),  # 最大提升迭代次数。
        depth=int(cat_cfg.get("depth", 6)),  # 对称树的目标深度。
        learning_rate=float(cat_cfg.get("learning_rate", 0.06)),  # 控制每轮新树修正预测的幅度。
        random_seed=int(cat_cfg.get("random_seed", random_seed)),  # 用于复现 CatBoost 的随机过程。
        verbose=bool(cat_cfg.get("verbose", False)),  # 是否输出训练进度。
        thread_count=-1,  # -1 使用所有可用 CPU 线程。
    )

    # 第二层：用折外预测训练多分类逻辑回归，学习怎样组合三个基模型的类别概率。
    meta_learner = LogisticRegression(
        C=float(meta_cfg.get("c", 1.0)),  # 正则化强度的倒数；越小越约束融合系数。
        max_iter=int(meta_cfg.get("max_iter", 500)),  # 逻辑回归求解器的最大迭代次数。
        random_state=int(meta_cfg.get("random_state", random_seed)),  # 传给需要随机过程的求解器；默认求解器不使用此参数。
    )

    stack_method = str(stacking_cfg.get("stack_method", "predict_proba"))
    passthrough = bool(stacking_cfg.get("passthrough", False))

    # 在当前配置下，逻辑回归用 3 个基模型的四类折外概率作输入，共 12 列。
    # 最终制图时，基模型用整个训练集拟合后产生概率，元模型再将其融合成四类概率。
    stacking_clf = StackingClassifier(
        estimators=[
            ("rf", rf_learner),
            ("lightgbm", lgb_learner),
            ("catboost", cat_learner),
        ],
        final_estimator=meta_learner,  # 第二层融合器。
        cv=splits,  # 使用已有的空间分组折索引生成折外预测。
        stack_method=stack_method,  # predict_proba 提供各类概率。
        passthrough=passthrough,  # 当前为 False，第二层不拼接原始 22 维特征。
        n_jobs=1,  # 基模型内部已并行；顺序调度各折，避免多层同时占满 CPU。
    )

    # fit 内部用 splits 生成元模型的训练数据。这里的验证折仍属于训练集，
    # 不能用它替代最终评价所用的外部留出地块。
    stacking_clf.fit(X_train_df, y_train)
    if not np.array_equal(stacking_clf.classes_, np.array(CLASS_ORDER)):
        raise ValueError(
            f"StackingClassifier fitted classes {stacking_clf.classes_} does not match CLASS_ORDER {CLASS_ORDER}"
        )

    # 5. 对全部有效对象预测四类概率
    all_features_df = pd.read_csv(objects.features_csv)
    if "segment_id" not in all_features_df.columns:
        raise ValueError(f"Column 'segment_id' missing from {objects.features_csv}")
    for f_col in feature_cols:
        if f_col not in all_features_df.columns:
            raise ValueError(f"Feature column '{f_col}' missing from {objects.features_csv}")

    X_all_df = all_features_df[feature_cols]
    probs_all = stacking_clf.predict_proba(X_all_df)  # 每行一个对象，四列按 CLASS_ORDER 排列。

    if probs_all.shape[1] != len(CLASS_ORDER):
        raise ValueError(
            f"Predicted probability columns count {probs_all.shape[1]} != {len(CLASS_ORDER)}"
        )
    if not np.allclose(probs_all.sum(axis=1), 1.0, atol=1e-4):
        raise ValueError("Predicted probabilities across classes do not sum to 1.0.")

    # 6. 将对象概率按 segment_id 回填至栅格像元
    prob_path = target_dir / "probabilities.tif"
    _write_probabilities(objects.segments, all_features_df["segment_id"].to_numpy(dtype=int),
                         probs_all, prob_path)

    # 8. 保存模型与元数据 model.joblib 与 model.json
    model_path = target_dir / "model.joblib"
    joblib.dump(stacking_clf, model_path)

    metadata_path = target_dir / "model.json"
    metadata_content = {
        # model_id 是模型标识。特征名与类别顺序用于解释模型输入列和概率波段。
        "model_id": str(stacking_cfg.get("model_id", "obia_stacking")),
        "year": int(inputs.key.year),
        "resolution_m": int(inputs.key.resolution_m),
        "feature_schema_id": str(ctx.config.get("feature_schema_id", FEATURE_SCHEMA_ID)),
        "feature_names": list(FEATURE_NAMES),
        "class_order": list(CLASS_ORDER),
        # 样本版本与划分号追溯训练来源，method_revision 标记算法版本，seed 支持复现分折与拟合。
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
        # train_object_count 是训练对象数，total_object_count 是全景制图的有效对象数。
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
