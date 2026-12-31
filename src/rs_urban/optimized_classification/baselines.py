"""在同一批人工标注像元上比较六波段支持向量机与十三维随机森林。"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

if "GDAL_DATA" not in os.environ:
    _conda_gdal_data = Path(sys.executable).parent / "Library" / "share" / "gdal"
    if _conda_gdal_data.exists():
        os.environ["GDAL_DATA"] = str(_conda_gdal_data)

import joblib
import numpy as np
import pandas as pd
import rasterio
import sklearn
from rasterio.windows import Window
from sklearn.ensemble import RandomForestClassifier
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVC

from rs_urban.contracts import ProjectContext
from rs_urban.optimized_classification.contracts import (
    CLASS_ORDER,
    FEATURE_NAMES,
    FEATURE_SCHEMA_ID,
    Inputs,
    SampleFiles,
)


def _predict_raster_blocks(
    model: Any,
    feat_path: Path,
    valid_mask_path: Path,
    out_path: Path,
    band_count: int,
    block_size: int = 256,
) -> None:
    """逐窗读取前 band_count 个特征波段，将掩膜内的有效像元排成样本行并写回预测类别。"""
    with rasterio.open(valid_mask_path) as vm_src, rasterio.open(feat_path) as feat_src:
        h = vm_src.height
        w = vm_src.width
        profile = vm_src.profile.copy()
        profile.update(
            dtype=rasterio.uint8,
            count=1,
            nodata=0,
            driver="GTiff",
        )

        band_indices = list(range(1, band_count + 1))

        with rasterio.open(out_path, "w", **profile) as dst:
            for r_off in range(0, h, block_size):
                win_h = min(block_size, h - r_off)
                for c_off in range(0, w, block_size):
                    win_w = min(block_size, w - c_off)
                    win = Window(c_off, r_off, win_w, win_h)

                    mask_block = vm_src.read(1, window=win)
                    valid_idx = mask_block == 1
                    pred_block = np.zeros((win_h, win_w), dtype=np.uint8)

                    if np.any(valid_idx):
                        feats_block = feat_src.read(band_indices, window=win).astype(np.float32)
                        # 同一掩膜先抽取有效像元，再按原顺序写回预测。转置后一个像元占一行。
                        x_block = feats_block[:, valid_idx].T
                        y_pred = model.predict(x_block)
                        pred_block[valid_idx] = y_pred.astype(np.uint8)

                    dst.write(pred_block, 1, window=win)


def train_predict_baselines(
    ctx: ProjectContext,
    inputs: Inputs,
    samples: SampleFiles,
    out_dir: Path,
    block_size: int = 256,
) -> dict[str, Path]:
    """用训练表中的行列号提取光谱，拟合两种像元模型并返回各自的分类图路径。
    六个反射率波段是两种模型的共同输入。随机森林还使用七个指数，
    两者的精度差同时包含模型选择与输入变量变化的影响。
    """
    if inputs.key.resolution_m != 30:
        return {}

    out_path = Path(out_dir)
    target_dir = out_path if out_path.name == "baselines" else out_path / "baselines"
    target_dir.mkdir(parents=True, exist_ok=True)

    train_df = pd.read_csv(samples.train_csv)
    rows = train_df["row"].to_numpy(dtype=int)
    cols = train_df["col"].to_numpy(dtype=int)
    y_train = train_df["class_id"].to_numpy(dtype=int)

    with rasterio.open(inputs.features) as feat_src:
        feat_13_bands = feat_src.read(list(range(1, 14))).astype(np.float32)

    # 按训练坐标一次取出十三列。SVM 只用六个反射率波段，RF 还读取七项指数。
    x_train_13 = feat_13_bands[:, rows, cols].T
    x_train_6 = x_train_13[:, :6]

    svm_cfg = ctx.config.get("baselines", {}).get("svm_6band", {})
    c_val = float(svm_cfg.get("c", 10.0))
    kernel_val = str(svm_cfg.get("kernel", "rbf"))
    gamma_val = svm_cfg.get("gamma", "scale")
    seed = int(ctx.config.get("random_seed", 42))

    # RBF 核使用光谱距离。流水线只用训练集估计各列的均值和尺度。
    svm_model = Pipeline(
        [
            ("scaler", StandardScaler()),
            ("classifier", SVC(kernel=kernel_val, C=c_val, gamma=gamma_val, random_state=seed)),
        ]
    )
    svm_model.fit(x_train_6, y_train)

    svm_joblib_path = target_dir / "svm_6band.joblib"
    joblib.dump(svm_model, svm_joblib_path)

    svm_json_path = target_dir / "svm_6band.json"
    svm_meta = {
        "model_id": "svm_6band",
        "year": inputs.key.year,
        "resolution_m": inputs.key.resolution_m,
        "feature_schema_id": FEATURE_SCHEMA_ID,
        "feature_names": list(FEATURE_NAMES[:6]),
        "class_order": list(CLASS_ORDER),
        "sample_version": ctx.config.get("sample_version", "v1"),
        "split_id": ctx.config.get("split_id", "spatial_stratified_v1"),
        "method_revision": ctx.config.get("method_revision", "xindu_opt_v1.0"),
        "seed": seed,
        "parameters": {
            "scaler": "StandardScaler",
            "kernel": kernel_val,
            "C": c_val,
            "gamma": gamma_val,
        },
        "library_versions": {
            "sklearn": sklearn.__version__,
            "numpy": np.__version__,
            "rasterio": rasterio.__version__,
            "joblib": joblib.__version__,
        },
        "train_sample_count": int(len(y_train)),
        "train_class_counts": {str(c): int(np.count_nonzero(y_train == c)) for c in CLASS_ORDER},
    }
    with open(svm_json_path, "w", encoding="utf-8") as f:
        json.dump(svm_meta, f, indent=2, ensure_ascii=False)

    svm_tif_path = target_dir / "svm_6band.tif"
    _predict_raster_blocks(
        svm_model,
        inputs.features,
        inputs.valid_mask,
        svm_tif_path,
        band_count=6,
        block_size=block_size,
    )

    rf_cfg = ctx.config.get("baselines", {}).get("rf_indices", {})
    n_estimators = int(rf_cfg.get("n_estimators", 300))
    min_samples_leaf = int(rf_cfg.get("min_samples_leaf", 2))
    max_features = rf_cfg.get("max_features", "sqrt")
    class_weight = rf_cfg.get("class_weight", "balanced_subsample")
    rf_seed = int(rf_cfg.get("random_state", 42))

    # 每次分裂只比较部分变量。balanced_subsample 逐树按抽样频数重新平衡各类。
    rf_model = RandomForestClassifier(
        n_estimators=n_estimators,
        min_samples_leaf=min_samples_leaf,
        max_features=max_features,
        class_weight=class_weight,
        random_state=rf_seed,
    )
    rf_model.fit(x_train_13, y_train)

    rf_joblib_path = target_dir / "rf_indices.joblib"
    joblib.dump(rf_model, rf_joblib_path)

    rf_json_path = target_dir / "rf_indices.json"
    rf_meta = {
        "model_id": "rf_indices",
        "year": inputs.key.year,
        "resolution_m": inputs.key.resolution_m,
        "feature_schema_id": FEATURE_SCHEMA_ID,
        "feature_names": list(FEATURE_NAMES[:13]),
        "class_order": list(CLASS_ORDER),
        "sample_version": ctx.config.get("sample_version", "v1"),
        "split_id": ctx.config.get("split_id", "spatial_stratified_v1"),
        "method_revision": ctx.config.get("method_revision", "xindu_opt_v1.0"),
        "seed": rf_seed,
        "parameters": {
            "n_estimators": n_estimators,
            "min_samples_leaf": min_samples_leaf,
            "max_features": max_features,
            "class_weight": class_weight,
            "random_state": rf_seed,
        },
        "library_versions": {
            "sklearn": sklearn.__version__,
            "numpy": np.__version__,
            "rasterio": rasterio.__version__,
            "joblib": joblib.__version__,
        },
        "train_sample_count": int(len(y_train)),
        "train_class_counts": {str(c): int(np.count_nonzero(y_train == c)) for c in CLASS_ORDER},
    }
    with open(rf_json_path, "w", encoding="utf-8") as f:
        json.dump(rf_meta, f, indent=2, ensure_ascii=False)

    rf_tif_path = target_dir / "rf_indices.tif"
    _predict_raster_blocks(
        rf_model,
        inputs.features,
        inputs.valid_mask,
        rf_tif_path,
        band_count=13,
        block_size=block_size,
    )

    return {
        "svm_6band": svm_tif_path,
        "rf_indices": rf_tif_path,
    }
