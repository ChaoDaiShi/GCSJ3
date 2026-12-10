"""阶段 C06 (分组折外 Stacking 集成) 单元与集成测试模块。

验证内容：
1. StratifiedGroupKFold 物化 5 折划分无组泄露、训练集四类齐全；
2. folds.csv 表头与折索引覆盖全体训练对象；
3. Stacking 模型 (RF + LightGBM + CatBoost + LogReg) 拟合并成功保存为 model.joblib 与 model.json；
4. 预测四类概率严格对应类别 1..4，且各有效像元四波段概率和为 1.0；
5. 同一对象内部像元概率严格相同；
6. 模型重载与参数一致性检验。
"""

from __future__ import annotations

import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import pytest
import rasterio

from rs_urban.contracts import ProjectContext
from rs_urban.optimized_classification.contracts import (
    CLASS_ORDER,
    FEATURE_NAMES,
    GridKey,
    Inputs,
    ObjectFiles,
    StackingFiles,
)
from rs_urban.optimized_classification.stacking import train_predict_stacking
from tests.optimized_classification.factory import (
    CLASS_FEATURE_PROFILES,
    TARGET_CRS,
    make_case,
)


def _setup_synthetic_objects(
    ctx: ProjectContext,
    inputs: Inputs,
    scratch_dir: Path,
) -> ObjectFiles:
    """构建用于 Stacking 单元验证的高保真对象与特征测试夹具。

    划分 24 个训练对象 (4 类 x 6 个地块组) 以及 13 个非训练对象，
    生成与网格严格对齐的 segments.tif、object_features.csv 与 train_objects.csv。
    """
    scratch_dir.mkdir(parents=True, exist_ok=True)
    with rasterio.open(inputs.valid_mask) as mask_src:
        mask_arr = mask_src.read(1)
        transform = mask_src.transform

    height, width = mask_arr.shape
    segments_arr = np.zeros((height, width), dtype=np.uint32)

    # 从 22 维特征栅格中读取像元特征以计算真实对象均值
    with rasterio.open(inputs.features) as feat_src:
        feat_arr = feat_src.read()  # (22, height, width)

    train_records: list[dict] = []
    all_records: list[dict] = []

    seg_id = 1
    # 构造 24 个训练对象：4 类，每类 6 个 2x2 像元地块
    class_row_bases = {1: 6, 2: 16, 3: 26, 4: 36}

    for c_id in CLASS_ORDER:
        r_base = class_row_bases[c_id]
        for g_idx in range(6):
            group_id = f"grp_c{c_id}_{g_idx + 1:02d}"
            c_base = 5 + g_idx * 4

            r0, r1 = r_base, r_base + 2
            c0, c1 = c_base, c_base + 2
            segments_arr[r0:r1, c0:c1] = seg_id

            # 提取 22 维像元均值特征
            block_feats = feat_arr[:, r0:r1, c0:c1]
            mean_feats = block_feats.reshape(22, -1).mean(axis=1)

            feat_dict = {
                "segment_id": seg_id,
                "valid_pixel_count": 4,
            }
            for idx, f_name in enumerate(FEATURE_NAMES):
                feat_dict[f_name] = float(mean_feats[idx])

            train_dict = {
                "segment_id": seg_id,
                "group_id": group_id,
                "class_id": c_id,
                "valid_pixel_count": 4,
            }
            train_dict.update({f: feat_dict[f] for f in FEATURE_NAMES})

            train_records.append(train_dict)
            all_records.append(feat_dict)
            seg_id += 1

    # 为其余有效像元分配若干非训练对象 (仅进入 object_features.csv)
    unassigned_valid = (mask_arr == 1) & (segments_arr == 0)
    unassigned_rows, unassigned_cols = np.where(unassigned_valid)
    if len(unassigned_rows) > 0:
        # 分配两个大背景对象
        mid = len(unassigned_rows) // 2
        bg1_rows, bg1_cols = unassigned_rows[:mid], unassigned_cols[:mid]
        bg2_rows, bg2_cols = unassigned_rows[mid:], unassigned_cols[mid:]

        for bg_rows, bg_cols in [(bg1_rows, bg1_cols), (bg2_rows, bg2_cols)]:
            segments_arr[bg_rows, bg_cols] = seg_id
            bg_feats = feat_arr[:, bg_rows, bg_cols].mean(axis=1)
            feat_dict = {
                "segment_id": seg_id,
                "valid_pixel_count": len(bg_rows),
            }
            for idx, f_name in enumerate(FEATURE_NAMES):
                feat_dict[f_name] = float(bg_feats[idx])
            all_records.append(feat_dict)
            seg_id += 1

    # 写出 segments.tif
    seg_tif_path = scratch_dir / "segments.tif"
    with rasterio.open(
        seg_tif_path,
        "w",
        driver="GTiff",
        height=height,
        width=width,
        count=1,
        dtype=np.uint32,
        crs=TARGET_CRS,
        transform=transform,
        nodata=0,
    ) as dst:
        dst.write(segments_arr, 1)

    # 写出 train_objects.csv
    train_csv_path = scratch_dir / "train_objects.csv"
    pd.DataFrame(train_records).to_csv(train_csv_path, index=False)

    # 写出 object_features.csv
    features_csv_path = scratch_dir / "object_features.csv"
    pd.DataFrame(all_records).to_csv(features_csv_path, index=False)

    return ObjectFiles(
        segments=seg_tif_path,
        features_csv=features_csv_path,
        train_csv=train_csv_path,
    )


def test_train_predict_stacking_workflow(tmp_path: Path) -> None:
    """端到端测试 Stacking 训练预测、产物生成与科学规范。"""
    ctx = make_case(tmp_path / "case")
    key = GridKey(2021, 30)

    # 加载上游输入契约
    p_dir = ctx.data / "processed" / "optimized_classification" / "2021" / "30m"
    inputs = Inputs(
        key=key,
        features=p_dir / "features.tif",
        valid_mask=p_dir / "valid_features.tif",
        grid=ctx.data / "processed" / "optimized_classification" / "grids" / "grid_30m.json",
        metadata=p_dir / "features.json",
    )

    objects = _setup_synthetic_objects(ctx, inputs, tmp_path / "test_objects")
    out_dir = tmp_path / "runs" / "r01" / "2021" / "30m"

    # 执行训练与预测
    stacking_files = train_predict_stacking(ctx, inputs, objects, out_dir)

    # 1. 验证输出产物存在且非空
    assert isinstance(stacking_files, StackingFiles)
    assert stacking_files.model.is_file()
    assert stacking_files.metadata.is_file()
    assert stacking_files.probabilities.is_file()

    folds_csv_path = stacking_files.model.parent / "folds.csv"
    assert folds_csv_path.is_file()

    # 2. 验证 folds.csv 结构与严格无组泄露
    df_folds = pd.read_csv(folds_csv_path)
    assert list(df_folds.columns) == ["segment_id", "group_id", "validation_fold"]
    assert len(df_folds) == 24  # 全部 24 个训练对象
    assert set(df_folds["validation_fold"].unique()) == {0, 1, 2, 3, 4}

    # 核验每折验证组互不重叠且与训练组无交集
    for fold in range(5):
        val_groups = set(df_folds[df_folds["validation_fold"] == fold]["group_id"])
        train_groups = set(df_folds[df_folds["validation_fold"] != fold]["group_id"])
        assert len(val_groups.intersection(train_groups)) == 0, f"Group leakage detected in fold {fold}"

    # 3. 验证 model.json 元数据格式与版本登记
    with open(stacking_files.metadata, "r", encoding="utf-8") as f:
        meta = json.load(f)
    assert meta["model_id"] == "obia_stacking"
    assert meta["year"] == 2021
    assert meta["resolution_m"] == 30
    assert meta["class_order"] == [1, 2, 3, 4]
    assert len(meta["folds"]) == 5
    for f_info in meta["folds"]:
        assert len(f_info["train_classes"]) == 4, "Every fold must train with all 4 classes"
    assert "scikit-learn" in meta["library_versions"]
    assert "lightgbm" in meta["library_versions"]
    assert "catboost" in meta["library_versions"]

    # 4. 验证 probabilities.tif 四波段概率栅格
    with rasterio.open(stacking_files.probabilities) as prob_src:
        assert prob_src.count == 4
        assert prob_src.dtypes[0] == "float32"
        assert prob_src.nodata == -9999.0
        prob_arr = prob_src.read()  # (4, height, width)

    with rasterio.open(inputs.valid_mask) as mask_src:
        mask_arr = mask_src.read(1)

    with rasterio.open(objects.segments) as seg_src:
        seg_arr = seg_src.read(1)

    # 验证有效像元概率和为 1.0，概率在 [0, 1] 区间
    valid_mapped = (mask_arr == 1) & (seg_arr > 0)
    valid_probs = prob_arr[:, valid_mapped]

    assert np.all(valid_probs >= 0.0)
    assert np.all(valid_probs <= 1.0)
    prob_sums = valid_probs.sum(axis=0)
    assert np.allclose(prob_sums, 1.0, atol=1e-4), "Probability sum must be 1.0 on all valid pixels"

    # 无效像元或区外像元保持 NoData (-9999.0)
    invalid_mask = mask_arr != 1
    assert np.all(prob_arr[:, invalid_mask] == -9999.0)

    # 5. 验证同一对象内像元概率严格一致
    for sid in range(1, 25):
        coords = np.where(seg_arr == sid)
        if len(coords[0]) > 1:
            first_prob = prob_arr[:, coords[0][0], coords[1][0]]
            for r, c in zip(coords[0][1:], coords[1][1:]):
                assert np.all(prob_arr[:, r, c] == first_prob), f"Probabilities inside segment {sid} not identical"

    # 6. 验证持久化模型重载与类别顺序
    loaded_clf = joblib.load(stacking_files.model)
    assert np.array_equal(loaded_clf.classes_, np.array([1, 2, 3, 4]))

    # 对典型特征向量推断，验证最高后验概率符合典型类别
    test_rows = [CLASS_FEATURE_PROFILES[c] for c in (1, 2, 3, 4)]
    test_df = pd.DataFrame(test_rows, columns=FEATURE_NAMES)
    pred_probs = loaded_clf.predict_proba(test_df)

    assert pred_probs.shape == (4, 4)
    pred_classes = np.argmax(pred_probs, axis=1) + 1
    assert np.array_equal(pred_classes, np.array([1, 2, 3, 4])), "Predicted classes should match profiles"


def test_sparse_segments_keep_unmodelled_pixels_as_nodata():
    from rs_urban.optimized_classification.stacking import _write_probabilities
    import tempfile
    from rasterio.transform import from_origin

    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        grid = np.array([[1, 0, 7], [1000000, 7, 1000001]], dtype=np.uint32)
        with rasterio.open(root/"segments.tif", "w", driver="GTiff", width=3, height=2,
                           count=1, dtype=grid.dtype, nodata=0, crs="EPSG:32648",
                           transform=from_origin(400000, 3400000, 30, 30)) as ds:
            ds.write(grid, 1)
        probabilities = np.array([[.1, .2, .3, .4], [.4, .3, .2, .1]], dtype=np.float32)
        _write_probabilities(root/"segments.tif", np.array([1000000, 1]), probabilities, root/"out.tif")
        with rasterio.open(root/"out.tif") as ds:
            arr = ds.read()
            np.testing.assert_array_equal(arr[:, 1, 0], probabilities[0])
            np.testing.assert_array_equal(arr[:, 0, 0], probabilities[1])
            assert (arr[:, (grid == 0) | (grid == 7) | (grid == 1000001)] == ds.nodata).all()
