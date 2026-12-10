"""阶段 C07 (有效域 DenseCRF 空间-光谱后处理) 单元与集成测试模块。

验证内容：
1. 离线 DenseCRF (NumPy 均值场) 的基础接口与推断数学属性 (形状、非负性、列和归一)；
2. 零成对势权重时，后处理输出结果与输入后验概率的 argmax + 1 严格 100% 一致；
3. 正成对势权重时，输出有效域严格与 valid_mask == 1 完全一致，有效像元类别严格属于 {1, 2, 3, 4}，无效像元为 0；
4. postprocess.json 完整记录 method="densecrf"、CRF 参数、有效像元数、运行耗时及峰值内存。
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
import rasterio

from rs_urban.contracts import ProjectContext
from rs_urban.optimized_classification.contracts import (
    CLASS_ORDER,
    FEATURE_NAMES,
    GridKey,
    Inputs,
    StackingFiles,
)
from rs_urban.optimized_classification.postprocess import DenseCRF, refine_classification
from tests.optimized_classification.factory import TARGET_CRS, make_case


def _setup_synthetic_probabilities(
    inputs: Inputs,
    scratch_dir: Path,
) -> StackingFiles:
    """构造合成 4 波段概率栅格与模型假文件，用于受控后处理测试。"""
    scratch_dir.mkdir(parents=True, exist_ok=True)
    with rasterio.open(inputs.valid_mask) as mask_src:
        mask_arr = mask_src.read(1)
        meta = mask_src.meta.copy()

    height, width = mask_arr.shape
    prob_arr = np.full((4, height, width), -9999.0, dtype=np.float32)

    valid_mask = mask_arr == 1

    # 在有效区域根据不同行段赋予明确倾向的四类概率分布
    # 行 0~12: Class 1 (0.85, 0.05, 0.05, 0.05)
    # 行 13~22: Class 2 (0.05, 0.85, 0.05, 0.05)
    # 行 23~32: Class 3 (0.05, 0.05, 0.85, 0.05)
    # 行 33~47: Class 4 (0.05, 0.05, 0.05, 0.85)
    slices_and_probs = [
        (slice(0, 13), [0.85, 0.05, 0.05, 0.05]),
        (slice(13, 23), [0.05, 0.85, 0.05, 0.05]),
        (slice(23, 33), [0.05, 0.05, 0.85, 0.05]),
        (slice(33, 48), [0.05, 0.05, 0.05, 0.85]),
    ]

    for row_slice, p_vec in slices_and_probs:
        sub_mask = valid_mask[row_slice, :]
        for b_idx in range(4):
            prob_arr[b_idx, row_slice, :][sub_mask] = p_vec[b_idx]

    # 写出 probabilities.tif
    prob_path = scratch_dir / "probabilities.tif"
    meta.update(
        count=4,
        dtype=rasterio.float32,
        nodata=-9999.0,
    )
    with rasterio.open(prob_path, "w", **meta) as dst:
        dst.write(prob_arr)
        dst.descriptions = [str(c) for c in CLASS_ORDER]

    # 创建假 model.joblib 与 model.json 供 StackingFiles 封装
    model_path = scratch_dir / "model.joblib"
    model_path.write_bytes(b"dummy_model")
    metadata_path = scratch_dir / "model.json"
    metadata_path.write_text(json.dumps({"model_id": "test_obia"}), encoding="utf-8")

    return StackingFiles(
        model=model_path,
        metadata=metadata_path,
        probabilities=prob_path,
    )


def test_densecrf_class_math_properties() -> None:
    """测试 DenseCRF 纯算法模块的基本属性与推断收敛性。"""
    n_nodes = 8
    n_classes = 4
    crf = DenseCRF(n_nodes, n_classes)

    # 构造均匀一元概率 U = -log(0.25)
    unary = -np.log(np.full((n_classes, n_nodes), 0.25, dtype=np.float32))
    crf.setUnaryEnergy(unary)

    # 添加 2 维空间成对势
    feats_spatial = np.random.randn(2, n_nodes).astype(np.float32)
    crf.addPairwiseEnergy(feats_spatial, compat=3.0)

    # 添加 5 维双边成对势
    feats_bilateral = np.random.randn(5, n_nodes).astype(np.float32)
    crf.addPairwiseEnergy(feats_bilateral, compat=5.0)

    q = crf.inference(5)
    assert q.shape == (n_classes, n_nodes)
    assert np.all(np.isfinite(q))
    assert np.all(q >= 0.0)
    assert np.all(q <= 1.0)
    col_sums = q.sum(axis=0)
    assert np.allclose(col_sums, 1.0, atol=1e-5)


def test_refine_rejects_missing_probabilities_inside_observed_area(tmp_path: Path) -> None:
    ctx = make_case(tmp_path / "case")
    directory = ctx.data / "processed/optimized_classification/2021/30m"
    inputs = Inputs(GridKey(2021, 30), directory/"features.tif", directory/"valid_features.tif",
                    directory/"grid.json", directory/"features.json")
    files = _setup_synthetic_probabilities(inputs, tmp_path/"stacking")
    with rasterio.open(inputs.valid_mask) as ds:
        row, col = np.argwhere(ds.read(1) == 1)[0]
    with rasterio.open(files.probabilities, "r+") as ds:
        data = ds.read()
        data[:, row, col] = ds.nodata
        ds.write(data)
    with pytest.raises(ValueError, match="四类概率"):
        refine_classification(ctx, inputs, files, tmp_path/"result")


def test_refine_zero_pairwise_matches_argmax(tmp_path: Path) -> None:
    """验证当空间与双边成对势权重均为 0 时，后处理输出严格等于 argmax(P) + 1。"""
    ctx = make_case(tmp_path / "case")
    key = GridKey(2021, 30)

    p_dir = ctx.data / "processed" / "optimized_classification" / "2021" / "30m"
    inputs = Inputs(
        key=key,
        features=p_dir / "features.tif",
        valid_mask=p_dir / "valid_features.tif",
        grid=ctx.data / "processed" / "optimized_classification" / "grids" / "grid_30m.json",
        metadata=p_dir / "features.json",
    )

    stacking = _setup_synthetic_probabilities(inputs, tmp_path / "stacking")
    out_dir = tmp_path / "output_zero_weight"

    # 执行 0 权重后处理
    final_tif = refine_classification(
        ctx,
        inputs,
        stacking,
        out_dir,
        spatial_weight=0.0,
        bilateral_weight=0.0,
    )

    assert final_tif.is_file()

    with rasterio.open(inputs.valid_mask) as mask_src:
        mask_arr = mask_src.read(1)

    with rasterio.open(stacking.probabilities) as prob_src:
        prob_arr = prob_src.read()

    with rasterio.open(final_tif) as final_src:
        final_arr = final_src.read(1)

    valid_mask = mask_arr == 1
    # 期望类别为 argmax(P, axis=0) + 1
    expected_classes = (np.argmax(prob_arr, axis=0) + 1).astype(np.uint8)

    # 验证有效像元严格一致
    assert np.array_equal(final_arr[valid_mask], expected_classes[valid_mask])

    # 验证无效像元严格为 0
    assert np.all(final_arr[~valid_mask] == 0)


def test_refine_positive_weights_and_json_recording(tmp_path: Path) -> None:
    """验证正权重 DenseCRF 输出的有效域一致性、类别在 1..4 以及 postprocess.json 记录。"""
    ctx = make_case(tmp_path / "case")
    key = GridKey(2021, 30)

    p_dir = ctx.data / "processed" / "optimized_classification" / "2021" / "30m"
    inputs = Inputs(
        key=key,
        features=p_dir / "features.tif",
        valid_mask=p_dir / "valid_features.tif",
        grid=ctx.data / "processed" / "optimized_classification" / "grids" / "grid_30m.json",
        metadata=p_dir / "features.json",
    )

    stacking = _setup_synthetic_probabilities(inputs, tmp_path / "stacking")
    out_dir = tmp_path / "output_crf"

    # 执行标准 DenseCRF (spatial=3.0, bilateral=5.0)
    final_tif = refine_classification(
        ctx,
        inputs,
        stacking,
        out_dir,
        spatial_weight=3.0,
        spatial_sigma_m=90.0,
        bilateral_weight=5.0,
        bilateral_spatial_sigma_m=240.0,
        bilateral_spectral_sigma=0.10,
        iterations=5,
    )

    assert final_tif.is_file()
    assert final_tif.name == "lulc_2021_30m.tif"

    # 1. 验证有效域与有效类别
    with rasterio.open(inputs.valid_mask) as mask_src:
        mask_arr = mask_src.read(1)

    with rasterio.open(final_tif) as final_src:
        assert final_src.dtypes[0] == "uint8"
        assert final_src.nodata == 0
        final_arr = final_src.read(1)

    valid_mask = mask_arr == 1
    valid_preds = final_arr[valid_mask]

    # 有效像元必须全部在类别 1..4 之间
    assert np.all(valid_preds >= 1)
    assert np.all(valid_preds <= 4)

    # 类别覆盖必须包含四类
    unique_classes = set(np.unique(valid_preds))
    assert unique_classes == {1, 2, 3, 4}

    # 无效像元必须严格为 0
    invalid_mask = ~valid_mask
    assert np.all(final_arr[invalid_mask] == 0)

    # 2. 验证 postprocess.json 参数与资源登记
    json_path = final_tif.parent / "postprocess.json"
    assert json_path.is_file()

    with open(json_path, "r", encoding="utf-8") as f:
        meta = json.load(f)

    assert meta["method"] == "densecrf"
    assert meta["year"] == 2021
    assert meta["resolution_m"] == 30
    assert meta["valid_pixel_count"] == int(np.sum(valid_mask))
    assert meta["elapsed_seconds"] > 0.0
    assert meta["peak_memory_mb"] >= 0.0

    params = meta["parameters"]
    assert params["spatial_weight"] == 3.0
    assert params["spatial_sigma_m"] == 90.0
    assert params["bilateral_weight"] == 5.0
    assert params["bilateral_spatial_sigma_m"] == 240.0
    assert params["bilateral_spectral_sigma"] == 0.10
    assert params["iterations"] == 5
    assert params["bilateral_bands"] == ["nir", "red", "green"]
