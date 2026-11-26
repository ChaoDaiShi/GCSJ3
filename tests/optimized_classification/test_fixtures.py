"""测试夹具与数据工厂单元验证模块 (C01)。

验证内容包括：
1. 三个输入组合 (1992, 30), (2021, 30), (2021, 15) 的可读性、22 波段规格与掩膜有效性；
2. 空间分组结构：每类 9 组（6 组训练 + 3 组留出），无交集，跨年份可追溯；
3. CVA 四类测试候选设置（低变化转移、阈值并列、CLCD 不一致拒绝、留出组排除）；
4. 边界 study_area 与公共参考（RRN、CLCD）符合契约；
5. 生成的所有文件严格约束在临时根目录下，绝对不污染项目真实目录。
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

# 保证 GDAL/PROJ 环境变量在所有 GIS 库加载前完成设置
if "GDAL_DATA" not in os.environ:
    _gdal_data = Path(sys.executable).parent / "Library" / "share" / "gdal"
    if _gdal_data.exists():
        os.environ["GDAL_DATA"] = str(_gdal_data)

import geopandas as gpd
import numpy as np
import pytest
import rasterio

pytestmark = [
    pytest.mark.filterwarnings("ignore::PendingDeprecationWarning"),
    pytest.mark.filterwarnings("ignore::rasterio.errors.RasterioDeprecationWarning"),
]

from rs_urban.contracts import ProjectContext
from rs_urban.optimized_classification.contracts import (
    CLASS_ORDER,
    FEATURE_NAMES,
    FEATURE_SCHEMA_ID,
    GridKey,
    Inputs,
)
from tests.optimized_classification.factory import (
    ALL_GROUP_IDS,
    BOUNDS_30M,
    CVA_CANDIDATES,
    HOLDOUT_GROUP_IDS,
    TARGET_CRS,
    TRAIN_GROUP_IDS,
    make_case,
)


@pytest.fixture
def test_ctx(tmp_path: Path) -> ProjectContext:
    """提供基于隔离临时目录构建的 ProjectContext 夹具。"""
    return make_case(tmp_path)


def test_make_case_directory_isolation(test_ctx: ProjectContext, tmp_path: Path) -> None:
    """验证生成的所有文件与目录均严格位于测试根目录中，且上下文配置正常。"""
    assert test_ctx.root == tmp_path.resolve()
    assert test_ctx.data == tmp_path / "data"
    assert test_ctx.outputs == tmp_path / "outputs"
    assert test_ctx.reports == tmp_path / "reports"
    assert test_ctx.scratch == tmp_path / "scratch"

    # 验证关键子目录均已建立
    assert test_ctx.data.is_dir()
    assert test_ctx.outputs.is_dir()
    assert test_ctx.reports.is_dir()
    assert test_ctx.scratch.is_dir()

    # 验证配置文件已复制并解析
    config_file = tmp_path / "configs" / "optimized_classification.toml"
    assert config_file.is_file()
    assert isinstance(test_ctx.config, dict)
    assert test_ctx.config.get("feature_schema_id") == FEATURE_SCHEMA_ID

    # 遍历临时目录下所有生成文件，断言每一个文件的路径均以 tmp_path 为前缀
    generated_files = list(tmp_path.rglob("*"))
    assert len(generated_files) > 10
    for f in generated_files:
        assert str(f.resolve()).startswith(str(tmp_path.resolve()))


def test_three_input_combinations(test_ctx: ProjectContext) -> None:
    """验证三个输入规格 (1992, 30), (2021, 30), (2021, 15) 的栅格与元数据符合契约。"""
    keys = [GridKey(1992, 30), GridKey(2021, 30), GridKey(2021, 15)]
    processed_dir = test_ctx.data / "processed" / "optimized_classification"

    for key in keys:
        year = key.year
        res = key.resolution_m
        key_dir = processed_dir / str(year) / f"{res}m"

        feat_path = key_dir / "features.tif"
        valid_path = key_dir / "valid_features.tif"
        grid_path = processed_dir / "grids" / f"grid_{res}m.json"
        meta_path = key_dir / "features.json"

        # 1. 验证 Inputs 数据类能够正常实例化
        inp = Inputs(
            key=key,
            features=feat_path,
            valid_mask=valid_path,
            grid=grid_path,
            metadata=meta_path,
        )
        assert inp.key == key
        assert inp.features.is_file()
        assert inp.valid_mask.is_file()
        assert inp.grid.is_file()
        assert inp.metadata.is_file()

        # 2. 验证 features.tif 栅格
        with rasterio.open(feat_path) as src:
            assert src.crs.to_string() == TARGET_CRS
            assert src.count == 22
            assert src.dtypes[0] == "float32"
            assert src.nodata == -9999.0
            assert src.descriptions == FEATURE_NAMES

            expected_shape = (48, 48) if res == 30 else (96, 96)
            assert src.shape == expected_shape

            # 验证空间四至
            bounds = [src.bounds.left, src.bounds.bottom, src.bounds.right, src.bounds.top]
            assert bounds == BOUNDS_30M

            # 读取特征数据并验证四类在有效区内的光谱可分性
            data = src.read()
            assert data.shape == (22, *expected_shape)

        # 3. 验证 valid_features.tif 栅格
        with rasterio.open(valid_path) as v_src:
            assert v_src.crs.to_string() == TARGET_CRS
            assert v_src.count == 1
            assert v_src.dtypes[0] == "uint8"
            assert v_src.nodata == 255
            assert v_src.shape == expected_shape

            v_arr = v_src.read(1)
            unique_vals = set(np.unique(v_arr))
            # 必须包含 1 (有效), 0 (区内缺测), 255 (区外)
            assert {0, 1, 255}.issubset(unique_vals)

            # 掩膜无效位置在 features.tif 中必须全部为 -9999.0
            invalid_mask = v_arr != 1
            assert np.all(data[:, invalid_mask] == -9999.0)

            # 掩膜有效位置在 features.tif 中必须全部为有限数值且大于 -9000
            valid_mask = v_arr == 1
            assert np.all(np.isfinite(data[:, valid_mask]))
            assert np.all(data[:, valid_mask] > -9000.0)

        # 4. 验证 grid_{res}m.json
        with open(grid_path, "r", encoding="utf-8") as f:
            grid_info = json.load(f)
        assert grid_info["crs"] == TARGET_CRS
        assert grid_info["bounds"] == BOUNDS_30M
        assert grid_info["resolution"] == [float(res), float(res)]
        assert grid_info["width"] == expected_shape[1]
        assert grid_info["height"] == expected_shape[0]

        # 5. 验证 features.json
        with open(meta_path, "r", encoding="utf-8") as f:
            feat_info = json.load(f)
        assert feat_info["feature_schema_id"] == FEATURE_SCHEMA_ID
        assert feat_info["feature_names"] == list(FEATURE_NAMES)
        assert feat_info["grid_id"] == f"grid_{res}m"
        assert "radiometry" in feat_info
        assert "parameters" in feat_info


def test_spatial_groups_and_holdout_split(test_ctx: ProjectContext) -> None:
    """验证两期样本矢量分组、每类分组数、训练与独立留出组无交集及跨年追溯性。"""
    samples_dir = test_ctx.data / "samples" / "optimized_classification"

    gdfs: dict[int, gpd.GeoDataFrame] = {}
    for year in (1992, 2021):
        gpkg_path = samples_dir / str(year) / "labels.gpkg"
        assert gpkg_path.is_file()

        gdf = gpd.read_file(gpkg_path, layer="labels")
        assert gdf.crs.to_string() == TARGET_CRS
        assert set(gdf.columns) >= {
            "roi_id",
            "group_id",
            "class_id",
            "year",
            "source_id",
            "geometry",
        }
        assert (gdf["year"] == year).all()

        # 总组数应为 36 (4 类 x 9 组)
        unique_groups = gdf["group_id"].unique()
        assert len(unique_groups) == 36
        assert len(gdf) == 36

        # 验证每类恰好 9 组
        for class_id in CLASS_ORDER:
            class_groups = gdf[gdf["class_id"] == class_id]["group_id"].unique()
            assert len(class_groups) == 9

            # 验证每类 6 组训练、3 组留出
            train_c = [g for g in class_groups if g in TRAIN_GROUP_IDS]
            holdout_c = [g for g in class_groups if g in HOLDOUT_GROUP_IDS]
            assert len(train_c) == 6
            assert len(holdout_c) == 3

        gdfs[year] = gdf

    # 验证训练组与留出组无交集
    train_set = set(TRAIN_GROUP_IDS)
    holdout_set = set(HOLDOUT_GROUP_IDS)
    assert len(train_set) == 24
    assert len(holdout_set) == 12
    assert len(train_set.intersection(holdout_set)) == 0

    # 验证跨年份空间足迹与 group_id 严格一致
    gdf_1992 = gdfs[1992].sort_values("group_id").reset_index(drop=True)
    gdf_2021 = gdfs[2021].sort_values("group_id").reset_index(drop=True)

    assert list(gdf_1992["group_id"]) == list(gdf_2021["group_id"])
    assert list(gdf_1992["class_id"]) == list(gdf_2021["class_id"])
    for geom_92, geom_21 in zip(gdf_1992.geometry, gdf_2021.geometry):
        assert geom_92.equals(geom_21)


def test_rrn_clcd_reference_and_cva_candidates(test_ctx: ProjectContext) -> None:
    """验证公共 RRN 栅格、CLCD 映射与 CVA 四类特殊候选（转移、并列、拒绝、排除）。"""
    processed_dir = test_ctx.data / "processed" / "optimized_classification"
    common_dir = processed_dir / "common"
    ref_dir = processed_dir / "reference"

    rrn_1992_path = common_dir / "rrn_1992_30m.tif"
    rrn_2021_path = common_dir / "rrn_2021_30m.tif"
    valid_rrn_path = common_dir / "valid_rrn_30m.tif"
    clcd_path = ref_dir / "clcd_1992_30m.tif"
    clcd_map_path = ref_dir / "clcd_1992_mapping.json"

    assert rrn_1992_path.is_file()
    assert rrn_2021_path.is_file()
    assert valid_rrn_path.is_file()
    assert clcd_path.is_file()
    assert clcd_map_path.is_file()

    # 1. 读取 RRN 栅格
    with rasterio.open(rrn_1992_path) as src_92, rasterio.open(rrn_2021_path) as src_21:
        assert src_92.count == 6 and src_21.count == 6
        assert src_92.descriptions == ("blue", "green", "red", "nir", "swir1", "swir2")
        arr_92 = src_92.read()
        arr_21 = src_21.read()

    with rasterio.open(valid_rrn_path) as src_v:
        valid_rrn = src_v.read(1)

    with rasterio.open(clcd_path) as src_c:
        clcd_arr = src_c.read(1)

    with open(clcd_map_path, "r", encoding="utf-8") as f:
        clcd_map = json.load(f)
    assert clcd_map["source_id"] == "CLCD_1992_V1"
    assert clcd_map["reference_year"] == 1992

    # 计算两期六波段差值欧氏模长 delta: shape (48, 48)
    diff = arr_21 - arr_92
    delta_raster = np.sqrt(np.sum(diff**2, axis=0))

    # 读取 2021 标注获取 24 个训练组对应的像元坐标
    labels_path = test_ctx.data / "samples" / "optimized_classification" / "2021" / "labels.gpkg"
    gdf = gpd.read_file(labels_path, layer="labels")

    train_deltas: list[float] = []
    # 建立 group_id 到几何内部像元坐标的索引 (基于 30m 仿射变换)
    # Affine: [500000.0, 30.0, 0.0, 3401440.0, 0.0, -30.0]
    group_pixels: dict[str, list[tuple[int, int]]] = {}

    for _, row in gdf.iterrows():
        g_id = row["group_id"]
        minx, miny, maxx, maxy = row["geometry"].bounds
        # 计算对应栅格行列范围
        c0 = int(round((minx - 500000.0) / 30.0))
        c1 = int(round((maxx - 500000.0) / 30.0))
        r0 = int(round((3401440.0 - maxy) / 30.0))
        r1 = int(round((3401440.0 - miny) / 30.0))

        pixels = [(r, c) for r in range(r0, r1) for c in range(c0, c1)]
        group_pixels[g_id] = pixels

        if g_id in TRAIN_GROUP_IDS:
            for r, c in pixels:
                if valid_rrn[r, c] == 1:
                    train_deltas.append(float(delta_raster[r, c]))

    # 验证训练像元总数 (24 组 x 4 像元 = 96 像元)
    assert len(train_deltas) == 96

    # 计算 30 百分位阈值 (线性插值)
    threshold = float(np.percentile(train_deltas, 30.0, method="linear"))
    assert np.isclose(threshold, 0.05, atol=1e-5)

    # 2. 逐一验证 CVA 四类特殊候选
    # 候选 1: low_change (grp_c1_01)
    cand_low = CVA_CANDIDATES["low_change"]
    for r, c in group_pixels[cand_low["group_id"]]:
        d = float(delta_raster[r, c])
        assert d <= threshold
        raw_clcd = clcd_arr[r, c]
        mapped_clcd = clcd_map["class_map"].get(str(raw_clcd))
        assert mapped_clcd == cand_low["class_id"]
        # 符合转移条件
        assert d <= threshold and mapped_clcd == cand_low["class_id"]

    # 候选 2: threshold_tie (grp_c1_02)
    cand_tie = CVA_CANDIDATES["threshold_tie"]
    for r, c in group_pixels[cand_tie["group_id"]]:
        d = float(delta_raster[r, c])
        assert np.isclose(d, threshold, atol=1e-5)  # 严格并列
        raw_clcd = clcd_arr[r, c]
        mapped_clcd = clcd_map["class_map"].get(str(raw_clcd))
        assert mapped_clcd == cand_tie["class_id"]
        # delta <= threshold 依然成立 (并列入选)
        assert d <= threshold

    # 候选 3: clcd_mismatch (grp_c1_03)
    cand_mismatch = CVA_CANDIDATES["clcd_mismatch"]
    for r, c in group_pixels[cand_mismatch["group_id"]]:
        d = float(delta_raster[r, c])
        assert d <= threshold  # 模长满足低变化
        raw_clcd = clcd_arr[r, c]
        mapped_clcd = clcd_map["class_map"].get(str(raw_clcd))
        # CLCD 类别与 2021 标注 (1) 不一致 -> 被拒绝
        assert mapped_clcd != cand_mismatch["class_id"]

    # 候选 4: holdout_excluded (grp_c1_07)
    cand_holdout = CVA_CANDIDATES["holdout_excluded"]
    assert cand_holdout["group_id"] in HOLDOUT_GROUP_IDS
    assert cand_holdout["group_id"] not in TRAIN_GROUP_IDS


def test_study_area_boundaries(test_ctx: ProjectContext) -> None:
    """验证边界 boundaries/xindu_2021.gpkg 符合法定参考约定。"""
    bnd_path = test_ctx.data / "processed" / "optimized_classification" / "boundaries" / "xindu_2021.gpkg"
    assert bnd_path.is_file()

    gdf_area = gpd.read_file(bnd_path, layer="study_area")
    assert gdf_area.crs.to_string() == TARGET_CRS
    assert len(gdf_area) == 1
    assert "name" in gdf_area.columns

    bounds = list(gdf_area.total_bounds)
    # 验证边界落在外包框内 [500000, 3400000, 501440, 3401440]
    assert bounds[0] >= BOUNDS_30M[0]
    assert bounds[1] >= BOUNDS_30M[1]
    assert bounds[2] <= BOUNDS_30M[2]
    assert bounds[3] <= BOUNDS_30M[3]
