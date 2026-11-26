"""优化分类契约与运行环境测试模块 (C00)。

测试内容包括：
1. GridKey 网格键约束校验与哈希表测试 (test_supported_grid_keys)
2. 22 维统一特征列表顺序、模式标识与四类编码测试 (test_feature_order)
3. 优化分类 TOML 配置文件加载及各模型参数完整性 (test_config_loading)
4. DenseCRF 环境探针与 4 节点/4 类最小推断诊断 (test_densecrf_probe)
"""

from __future__ import annotations

from pathlib import Path

import pytest

from rs_urban.optimized_classification.contracts import (
    CLASS_NAMES,
    CLASS_ORDER,
    FEATURE_NAMES,
    FEATURE_SCHEMA_ID,
    GridKey,
    Inputs,
    ObjectFiles,
    SampleFiles,
    StackingFiles,
    load_optimized_config,
    probe_densecrf,
)


def test_supported_grid_keys() -> None:
    """验证 GridKey 仅支持契约允许的 (1992, 30), (2021, 30), (2021, 15)。"""
    # 允许的三个网格键初始化
    k1992_30 = GridKey(1992, 30)
    k2021_30 = GridKey(2021, 30)
    k2021_15 = GridKey(2021, 15)

    assert k1992_30.year == 1992 and k1992_30.resolution_m == 30
    assert k2021_30.year == 2021 and k2021_30.resolution_m == 30
    assert k2021_15.year == 2021 and k2021_15.resolution_m == 15

    # 支持作为字典键与集合元素 (hashable)
    grid_map = {
        k1992_30: "1992_30m",
        k2021_30: "2021_30m",
        k2021_15: "2021_15m",
    }
    assert len(grid_map) == 3
    assert grid_map[GridKey(1992, 30)] == "1992_30m"

    # 支持元组比较与解包
    assert k1992_30 == (1992, 30)
    y, r = k2021_15
    assert y == 2021 and r == 15

    # 不允许的年份或分辨率必须抛出 ValueError
    unsupported_cases = [
        (1992, 15),
        (2020, 30),
        (2021, 10),
        (2000, 30),
        (1990, 30),
    ]
    for year, res in unsupported_cases:
        with pytest.raises(ValueError, match="Unsupported GridKey"):
            GridKey(year, res)

    # 验证 Inputs 数据类与 GridKey 的协作
    inp = Inputs(
        key=k1992_30,
        features=Path("features.tif"),
        valid_mask=Path("valid.tif"),
        grid=Path("grid.json"),
        metadata=Path("meta.json"),
    )
    assert inp.key == (1992, 30)
    assert isinstance(inp.features, Path)

    # 验证 SampleFiles, ObjectFiles, StackingFiles 数据类正常初始化
    samples = SampleFiles(train_csv=Path("train.csv"), holdout_mask=Path("holdout.tif"))
    assert isinstance(samples.train_csv, Path)

    objs = ObjectFiles(
        segments=Path("seg.tif"),
        features_csv=Path("feat.csv"),
        train_csv=Path("train_obj.csv"),
    )
    assert isinstance(objs.segments, Path)

    stack = StackingFiles(
        model=Path("model.joblib"),
        metadata=Path("model.json"),
        probabilities=Path("prob.tif"),
    )
    assert isinstance(stack.model, Path)


def test_feature_order() -> None:
    """验证特征严格 22 维结构、名称顺序、类别顺序与模式 ID。"""
    # 模式 ID
    assert FEATURE_SCHEMA_ID == "xindu_f22_v1"

    # 严格 22 维特征
    assert len(FEATURE_NAMES) == 22

    # 6 个地表反射率波段
    assert FEATURE_NAMES[0:6] == ("blue", "green", "red", "nir", "swir1", "swir2")

    # 7 种光谱指数
    assert FEATURE_NAMES[6:13] == ("ndvi", "savi", "mndwi", "ndbi", "ui", "bsi", "ibi")

    # 3 种 NIR GLCM 纹理特征
    assert FEATURE_NAMES[13:16] == ("glcm_contrast", "glcm_variance", "glcm_entropy")

    # 2 种 NIR 统计特征
    assert FEATURE_NAMES[16:18] == ("nir_mean", "nir_std")

    # 4 种地形与水文特征
    assert FEATURE_NAMES[18:22] == ("elevation_m", "slope_deg", "twi", "river_distance_m")

    # 类别编码固定 (1, 2, 3, 4)
    assert CLASS_ORDER == (1, 2, 3, 4)
    assert tuple(CLASS_NAMES.keys()) == CLASS_ORDER
    assert CLASS_NAMES[1] == "城镇及建设用地"
    assert CLASS_NAMES[2] == "耕地"
    assert CLASS_NAMES[3] == "林草植被"
    assert CLASS_NAMES[4] == "水体"


def test_config_loading() -> None:
    """验证从 configs/optimized_classification.toml 加载全部契约参数。"""
    cfg = load_optimized_config()

    # 基础配置项核验
    assert cfg["schema_version"] == 1
    assert cfg["method_revision"] == "xindu_opt_v1.0"
    assert cfg["feature_schema_id"] == "xindu_f22_v1"
    assert cfg["random_seed"] == 42
    assert cfg["classes"]["order"] == [1, 2, 3, 4]

    # 特征列表必须完全吻合
    assert cfg["features"]["order"] == list(FEATURE_NAMES)
    assert len(cfg["features"]["order"]) == 22
    assert cfg["features"]["savi_l"] == 0.5
    assert cfg["features"]["glcm_window_size"] == 5

    # 样本与 CVA 参数
    assert cfg["sampling"]["train_fraction"] == 0.70
    assert cfg["sampling"]["holdout_fraction"] == 0.30
    assert cfg["cva"]["percentile"] == 30.0

    # 基线模型参数核验
    assert cfg["baselines"]["svm_6band"]["c"] == 10.0
    assert cfg["baselines"]["svm_6band"]["kernel"] == "rbf"
    assert cfg["baselines"]["svm_6band"]["gamma"] == "scale"
    assert cfg["baselines"]["svm_6band"]["feature_count"] == 6

    assert cfg["baselines"]["rf_indices"]["n_estimators"] == 300
    assert cfg["baselines"]["rf_indices"]["min_samples_leaf"] == 2
    assert cfg["baselines"]["rf_indices"]["max_features"] == "sqrt"
    assert cfg["baselines"]["rf_indices"]["class_weight"] == "balanced_subsample"
    assert cfg["baselines"]["rf_indices"]["feature_count"] == 13

    # SLIC 对象参数核验
    assert cfg["segmentation"]["slic"]["compactness"] == 15.0
    assert cfg["segmentation"]["slic"]["target_segment_area_m2"] == 5400.0
    assert cfg["segmentation"]["slic"]["channels"] == ["nir", "red", "green"]

    # Stacking 集成参数核验
    assert cfg["stacking"]["n_splits"] == 5
    assert cfg["stacking"]["stack_method"] == "predict_proba"
    assert cfg["stacking"]["rf"]["n_estimators"] == 300
    assert cfg["stacking"]["rf"]["max_depth"] == 18
    assert cfg["stacking"]["lightgbm"]["n_estimators"] == 300
    assert cfg["stacking"]["lightgbm"]["learning_rate"] == 0.05
    assert cfg["stacking"]["catboost"]["iterations"] == 300
    assert cfg["stacking"]["catboost"]["depth"] == 6
    assert cfg["stacking"]["meta_learner"]["c"] == 1.0
    assert cfg["stacking"]["meta_learner"]["max_iter"] == 500

    # DenseCRF 参数核验
    assert cfg["postprocess"]["densecrf"]["spatial_weight"] == 3.0
    assert cfg["postprocess"]["densecrf"]["spatial_sigma_m"] == 90.0
    assert cfg["postprocess"]["densecrf"]["bilateral_weight"] == 5.0
    assert cfg["postprocess"]["densecrf"]["bilateral_spatial_sigma_m"] == 240.0
    assert cfg["postprocess"]["densecrf"]["bilateral_spectral_sigma"] == 0.10
    assert cfg["postprocess"]["densecrf"]["iterations"] == 5

    # 评价指标门槛核验: 最低 0.75, 目标 0.88
    assert cfg["evaluation"]["minimum_oa_exclusive"] == 0.75
    assert cfg["evaluation"]["target_oa_exclusive"] == 0.88
    assert cfg["evaluation"]["minimum_holdout_groups_per_class"] == 2


def test_densecrf_probe() -> None:
    """测试 DenseCRF 环境探针与 4 节点/4 类最小推断或依赖状态诊断 (G0/G2 门槛)。"""
    probe = probe_densecrf()
    assert isinstance(probe, dict)
    assert "status" in probe
    assert "executable" in probe
    assert "python_version" in probe

    # 状态必须是 passed (已安装且推断成功) 或 blocked_environment (缺失 C++ 依赖)
    assert probe["status"] in {"passed", "blocked_environment"}

    if probe["available"]:
        assert probe["status"] == "passed"
        details = probe["details"]
        assert details["shape"] == [4, 4]
        assert details["finite"] is True
        assert details["col_sums_approx_one"] is True
    else:
        assert probe["status"] == "blocked_environment"
        assert "pydensecrf" in probe.get("error", "").lower()
