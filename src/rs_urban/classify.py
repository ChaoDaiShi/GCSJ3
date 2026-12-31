"""历史像元随机森林的训练与制图，以及对象四分类和不透水面实验共用的单模型。"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Iterator

import joblib
import numpy as np
import pandas as pd
import rasterio
from rasterio.windows import Window
from sklearn.ensemble import ExtraTreesClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.neighbors import KNeighborsClassifier
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.utils.class_weight import compute_sample_weight

from rs_urban.contracts import ClassificationData, ProjectContext


SINGLE_MODELS = ("mlp", "knn", "logistic", "extra_trees")


def fit_single_model(algorithm: str, x, labels: np.ndarray, seed: int) -> Pipeline | ExtraTreesClassifier:
    """在一张训练特征表上拟合指定的单分类器。

    Args:
        algorithm: extra_trees、mlp、knn 或 logistic。
        x: 每行一个训练对象或像元，每列一个数值特征。
        labels: 与行顺序一致的类别。四分类用 1 至 4，二分类用 0 和 1。
        seed: 随机阈值或网络初始权重使用的种子。

    Returns:
        已拟合的极端随机树或标准化流水线。概率列对应模型的 classes_。

    Raises:
        ValueError: 未登记该模型名称。
    """
    if algorithm == "extra_trees":
        # 极端随机树使用全部训练行，对候选变量随机试切分阈值，再按不纯度下降择优。
        model = ExtraTreesClassifier(n_estimators=240, min_samples_leaf=2, max_features="sqrt",
                                     bootstrap=False, n_jobs=4, random_state=seed)
        return model.fit(x, labels, sample_weight=compute_sample_weight("balanced", labels))
    if algorithm == "mlp":
        # 单隐层通过 tanh 学习非线性组合，L-BFGS 优化权重，alpha 控制 L2 惩罚。
        classifier = MLPClassifier(hidden_layer_sizes=(32,), activation="tanh", solver="lbfgs",
                                   alpha=1.0, max_iter=1500, random_state=seed)
    elif algorithm == "knn":
        # 预测时遍历训练样本，选出特征距离最小的七个邻居。这里没有用地图坐标找邻居。
        classifier = KNeighborsClassifier(n_neighbors=7, weights="distance", algorithm="brute")
    elif algorithm == "logistic":
        # 独立逻辑回归直接拟合地表变量，区别于融合阶段以其他模型的概率为输入。
        classifier = LogisticRegression(C=1.0, max_iter=1000)
    else:
        raise ValueError(f"未知单模型：{algorithm}")
    # KNN 距离、线性得分和隐藏层激活都受量纲影响。拟合标准化器时只使用当前训练行。
    pipeline = Pipeline([("scale", StandardScaler()), ("classifier", classifier)])
    if algorithm == "knn":
        # KNN 按邻居距离投票。后面的神经网络和逻辑回归才需要加权训练损失。
        return pipeline.fit(x, labels)
    weights = compute_sample_weight("balanced", labels)
    return pipeline.fit(x, labels, classifier__sample_weight=weights)


def hex_to_rgba(hex_color: str) -> tuple[int, int, int, int]:
    """把带或不带井号的六位十六进制颜色拆成 RGB 分量，并设置完全不透明的 Alpha。"""
    hex_color = hex_color.lstrip("#")
    r = int(hex_color[0:2], 16)
    g = int(hex_color[2:4], 16)
    b = int(hex_color[4:6], 16)
    return (r, g, b, 255)


def build_colormap(
    classes_config: list[dict[str, Any]],
    nodata_code: int = 0,
) -> dict[int, tuple[int, int, int, int]]:
    """从地类编号生成栅格颜色表，无数据编码对应透明背景。"""
    colormap: dict[int, tuple[int, int, int, int]] = {nodata_code: (0, 0, 0, 0)}
    for cls in classes_config:
        code = int(cls["code"])
        color_hex = cls["color"]
        colormap[code] = hex_to_rgba(color_hex)
    return colormap


def iter_windows(width: int, height: int, chunk_size: int = 512) -> Iterator[Window]:
    """按从上到下、从左到右的顺序生成读取窗口，最后一行和一列按剩余范围裁短。"""
    for y in range(0, height, chunk_size):
        h = min(chunk_size, height - y)
        for x in range(0, width, chunk_size):
            w = min(chunk_size, width - x)
            yield Window(x, y, w, h)


def train_classifier(
    train_csv_path: Path,
    split_json_path: Path,
    config: dict[str, Any],
    year: int,
) -> tuple[RandomForestClassifier, dict[str, Any], dict[str, Any]]:
    """从当年训练 CSV 构造特征矩阵和类别向量，拟合像元随机森林。
    特征列顺序取自配置，划分文件用于记录样本版本。返回拟合好的分类器、
    包含特征顺序的保存对象以及样本数量、参数与输入摘要等训练记录。
    """
    if not train_csv_path.exists():
        raise FileNotFoundError(f"Training dataset not found: {train_csv_path}")
    if not split_json_path.exists():
        raise FileNotFoundError(f"Split metadata not found: {split_json_path}")

    train_df = pd.read_csv(train_csv_path)

    if "class_id" not in train_df.columns:
        raise KeyError(f"Missing required 'class_id' column in {train_csv_path}")

    # 训练和制图必须使用相同列序。年份、地块编号和标签都不作为模型输入。
    feature_order = list(config["features"]["order"])
    missing_features = [col for col in feature_order if col not in train_df.columns]
    if missing_features:
        raise KeyError(
            f"Training dataset {train_csv_path} is missing configured feature columns: {missing_features}"
        )

    X = train_df[feature_order].to_numpy(dtype=np.float32)
    y = train_df["class_id"].to_numpy(dtype=np.int32)

    model_cfg = config.get("model", {})
    algorithm = model_cfg.get("algorithm", "random_forest")
    if algorithm != "random_forest":
        raise ValueError(
            f"Unsupported algorithm '{algorithm}' in config. Only 'random_forest' is supported."
        )

    random_seed = config.get("random_seed", 42)
    n_estimators = model_cfg.get("n_estimators", 300)
    min_samples_leaf = model_cfg.get("min_samples_leaf", 2)
    max_features = model_cfg.get("max_features", "sqrt")
    class_weight = model_cfg.get("class_weight", "balanced_subsample")
    n_jobs = model_cfg.get("n_jobs", -1)

    # 每棵树有放回抽样，节点分裂时随机考察部分特征，降低树之间的相关性。
    estimator = RandomForestClassifier(
        n_estimators=n_estimators,
        min_samples_leaf=min_samples_leaf,
        max_features=max_features,
        class_weight=class_weight,
        n_jobs=n_jobs,
        random_state=random_seed,
    )
    estimator.fit(X, y)

    with open(split_json_path, "r", encoding="utf-8") as f:
        split_meta_obj = json.load(f)
    split_sha256 = split_meta_obj.get("split_sha256")
    if not split_sha256:
        split_bytes = split_json_path.read_bytes()
        split_sha256 = hashlib.sha256(split_bytes).hexdigest()

    train_bytes = train_csv_path.read_bytes()
    train_sha256 = hashlib.sha256(train_bytes).hexdigest()

    configured_classes = [int(c["code"]) for c in config.get("classes", [])]
    class_codes = configured_classes if configured_classes else sorted(int(c) for c in np.unique(y))

    model_dict: dict[str, Any] = {
        "estimator": estimator,
        "feature_names": feature_order,
        "class_codes": class_codes,
        "year": int(year),
        "config": model_cfg,
        "split_sha256": split_sha256,
    }

    pixels_per_class = {
        int(k): int(v) for k, v in train_df["class_id"].value_counts().sort_index().items()
    }
    groups_per_class: dict[int, int] = {}
    if "group_id" in train_df.columns:
        for cls_code in sorted(train_df["class_id"].unique()):
            groups_per_class[int(cls_code)] = int(
                train_df[train_df["class_id"] == cls_code]["group_id"].nunique()
            )
        num_groups = int(train_df["group_id"].nunique())
    else:
        num_groups = 0

    num_split_train_groups = int(split_meta_obj.get("train_groups_count", 0))
    num_dropped_train_groups = max(0, num_split_train_groups - num_groups)

    report_dict: dict[str, Any] = {
        "schema_version": 1,
        "year": int(year),
        "num_training_groups": num_groups,
        "num_split_training_groups": num_split_train_groups,
        "num_dropped_train_groups": num_dropped_train_groups,
        "num_training_pixels": int(len(train_df)),
        "pixels_per_class": pixels_per_class,
        "groups_per_class": groups_per_class,
        "feature_names": feature_order,
        "model_parameters": {
            "algorithm": algorithm,
            "n_estimators": n_estimators,
            "min_samples_leaf": min_samples_leaf,
            "max_features": max_features,
            "class_weight": class_weight,
            "n_jobs": n_jobs,
            "random_state": random_seed,
        },
        "split_sha256": split_sha256,
        "train_csv_sha256": train_sha256,
        "train_input_summary": {
            "train_csv": str(train_csv_path),
            "split_json": str(split_json_path),
        },
    }

    return estimator, model_dict, report_dict


def predict_raster_windowed(
    features_path: Path,
    valid_features_path: Path,
    output_raw_path: Path,
    estimator: RandomForestClassifier,
    feature_names: list[str],
    classes_config: list[dict[str, Any]],
    float_nodata: float = -9999.0,
    class_nodata: int = 0,
    chunk_size: int = 512,
) -> None:
    """按训练列序分窗预测，在原网格写出单波段类别图。
    输入栅格、有效掩膜和输出图共享同一套行列索引。只有掩膜有效且所有
    输入变量都有观测的位置才送入模型，其余位置写 class_nodata。
    """
    if not features_path.exists():
        raise FileNotFoundError(f"Features raster not found: {features_path}")
    if not valid_features_path.exists():
        raise FileNotFoundError(f"Valid features raster not found: {valid_features_path}")

    with rasterio.open(features_path) as feat_src, rasterio.open(valid_features_path) as valid_src:
        if feat_src.crs != valid_src.crs:
            raise ValueError(
                f"CRS mismatch: features ({feat_src.crs}) vs valid_features ({valid_src.crs})"
            )
        if feat_src.transform != valid_src.transform:
            raise ValueError(
                f"Transform mismatch: features ({feat_src.transform}) vs valid_features ({valid_src.transform})"
            )
        if (feat_src.width, feat_src.height) != (valid_src.width, valid_src.height):
            raise ValueError(
                f"Dimension mismatch: features ({feat_src.width}x{feat_src.height}) "
                f"vs valid_features ({valid_src.width}x{valid_src.height})"
            )

        if feat_src.descriptions and all(feat_src.descriptions):
            descriptions_list = list(feat_src.descriptions)
            if descriptions_list != feature_names:
                raise ValueError(
                    f"Band descriptions {descriptions_list} in {features_path} "
                    f"do not match expected feature order {feature_names}"
                )

        if feat_src.count != len(feature_names):
            raise ValueError(
                f"Band count mismatch: features raster has {feat_src.count} bands, "
                f"expected {len(feature_names)} ({feature_names})"
            )

        output_raw_path.parent.mkdir(parents=True, exist_ok=True)

        profile = {
            "driver": "GTiff",
            "count": 1,
            "dtype": rasterio.uint8,
            "nodata": class_nodata,
            "crs": feat_src.crs,
            "transform": feat_src.transform,
            "width": feat_src.width,
            "height": feat_src.height,
            "compress": "deflate",
            "tiled": True,
            "blockxsize": 256,
            "blockysize": 256,
        }

        with rasterio.open(output_raw_path, "w", **profile) as out_dst:
            for window in iter_windows(feat_src.width, feat_src.height, chunk_size=chunk_size):
                feat_block = feat_src.read(window=window)
                valid_block = valid_src.read(1, window=window)

                valid_mask = (valid_block == 1)
                for b_idx in range(feat_block.shape[0]):
                    band_slice = feat_block[b_idx]
                    valid_mask &= np.isfinite(band_slice) & (band_slice != float_nodata)

                out_block = np.full((window.height, window.width), class_nodata, dtype=np.uint8)

                if np.any(valid_mask):
                    X_window = feat_block[:, valid_mask].T
                    # 预测输出沿用选中像元的次序，可直接借同一个掩膜写回原网格。
                    preds = estimator.predict(X_window)
                    out_block[valid_mask] = preds.astype(np.uint8)

                out_dst.write(out_block, 1, window=window)

            colormap = build_colormap(classes_config=classes_config, nodata_code=class_nodata)
            out_dst.write_colormap(1, colormap)


def train_predict(ctx: ProjectContext, year: int) -> ClassificationData:
    """完成一个年份的像元 RF 训练与制图，保存模型、训练记录并返回分类成果路径。"""
    if year not in ctx.config.get("years", [1992, 2021]):
        raise ValueError(
            f"Requested year {year} is not declared in project.toml years: {ctx.config.get('years')}"
        )

    train_csv = ctx.data / "processed" / "samples" / str(year) / "train.csv"
    split_json = ctx.data / "processed" / "samples" / str(year) / "split.json"
    features_raster = ctx.data / "processed" / str(year) / "features_30m.tif"
    valid_features_raster = ctx.data / "processed" / str(year) / "valid_features_30m.tif"

    model_path = ctx.outputs / "models" / str(year) / "rf.joblib"
    raw_raster = ctx.outputs / "rasters" / f"lulc_{year}_raw_30m.tif"
    report_json = ctx.reports / "accuracy" / f"training_{year}.json"

    estimator, model_dict, report_dict = train_classifier(
        train_csv_path=train_csv,
        split_json_path=split_json,
        config=ctx.config,
        year=year,
    )

    model_path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(model_dict, model_path)

    def fmt_path(p: Path) -> str:
        """项目内文件用相对位置登记，外部输入保留原始路径。"""
        try:
            return str(p.relative_to(ctx.root))
        except ValueError:
            return str(p)

    report_dict["train_input_summary"]["features_raster"] = fmt_path(features_raster)
    report_dict["train_input_summary"]["valid_features_raster"] = fmt_path(valid_features_raster)

    report_json.parent.mkdir(parents=True, exist_ok=True)
    with open(report_json, "w", encoding="utf-8") as f:
        json.dump(report_dict, f, indent=2, ensure_ascii=False)

    feature_names = list(ctx.config["features"]["order"])
    classes_config = list(ctx.config.get("classes", []))
    float_nodata = float(ctx.config.get("float_nodata", -9999.0))
    class_nodata = int(ctx.config.get("class_nodata", 0))

    predict_raster_windowed(
        features_path=features_raster,
        valid_features_path=valid_features_raster,
        output_raw_path=raw_raster,
        estimator=estimator,
        feature_names=feature_names,
        classes_config=classes_config,
        float_nodata=float_nodata,
        class_nodata=class_nodata,
    )

    return ClassificationData(year=int(year), model=model_path, raw=raw_raster)
