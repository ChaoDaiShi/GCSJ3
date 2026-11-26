"""测试夹具与测试用例工厂模块 (C01)。

依据 2026-11-10 优化分类并发开发计划 (C01 规范)，构建隔离的测试目录树、
合成 48x48 30m 网格与 96x96 15m 网格数据、22 维标准特征、空间分组标注矢量、
两期 RRN、CLCD 参考栅格及 CVA 转移测试候选，并组装 ProjectContext 返回。
"""

from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any

# 确保 GDAL_DATA 在 Windows 环境下正确定位以消除运行警告
if "GDAL_DATA" not in os.environ:
    _conda_gdal_data = Path(sys.executable).parent / "Library" / "share" / "gdal"
    if _conda_gdal_data.exists():
        os.environ["GDAL_DATA"] = str(_conda_gdal_data)

import geopandas as gpd
import numpy as np
import rasterio
from rasterio.transform import Affine, from_origin
from shapely.geometry import box

from rs_urban.contracts import ProjectContext
from rs_urban.optimized_classification.contracts import (
    CLASS_NAMES,
    CLASS_ORDER,
    FEATURE_NAMES,
    FEATURE_SCHEMA_ID,
    GridKey,
    load_optimized_config,
)

# ---------------------------------------------------------------------------
# 网格常数与分组定义
# ---------------------------------------------------------------------------

BOUNDS_30M: list[float] = [500000.0, 3400000.0, 501440.0, 3401440.0]
TARGET_CRS: str = "EPSG:32648"

# 30m 网格规格 (48 x 48)
GRID_SPEC_30M: dict[str, Any] = {
    "schema_version": 1,
    "crs": TARGET_CRS,
    "bounds": BOUNDS_30M,
    "resolution": [30.0, 30.0],
    "width": 48,
    "height": 48,
    "transform": [500000.0, 30.0, 0.0, 3401440.0, 0.0, -30.0],
}

# 15m 网格规格 (96 x 96)
GRID_SPEC_15M: dict[str, Any] = {
    "schema_version": 1,
    "crs": TARGET_CRS,
    "bounds": BOUNDS_30M,
    "resolution": [15.0, 15.0],
    "width": 96,
    "height": 96,
    "transform": [500000.0, 15.0, 0.0, 3401440.0, 0.0, -15.0],
}

# 每类 9 个空间组：01~06 训练组 (6组)，07~09 独立留出组 (3组)
TRAIN_GROUP_IDS: tuple[str, ...] = tuple(
    f"grp_c{c}_{g:02d}" for c in CLASS_ORDER for g in range(1, 7)
)
HOLDOUT_GROUP_IDS: tuple[str, ...] = tuple(
    f"grp_c{c}_{g:02d}" for c in CLASS_ORDER for g in range(7, 10)
)
ALL_GROUP_IDS: tuple[str, ...] = TRAIN_GROUP_IDS + HOLDOUT_GROUP_IDS

# CVA 四类特殊候选定义
CVA_CANDIDATES: dict[str, dict[str, Any]] = {
    "low_change": {
        "group_id": "grp_c1_01",
        "roi_id_2021": "roi_2021_c1_01",
        "expected_delta": 0.0,
        "clcd_code": 8,
        "clcd_mapped_class": 1,
        "class_id": 1,
        "is_train_group": True,
        "expected_transferred": True,
        "description": "低变化且 CLCD 映射类别与 2021 标注一致，满足向 1992 年转移条件",
    },
    "threshold_tie": {
        "group_id": "grp_c1_02",
        "roi_id_2021": "roi_2021_c1_02",
        "expected_delta": 0.05,
        "clcd_code": 8,
        "clcd_mapped_class": 1,
        "class_id": 1,
        "is_train_group": True,
        "expected_transferred": True,
        "description": "六波段差异欧氏模长恰好等于第 30 百分位阈值 (delta <= threshold 并列成立)",
    },
    "clcd_mismatch": {
        "group_id": "grp_c1_03",
        "roi_id_2021": "roi_2021_c1_03",
        "expected_delta": 0.0,
        "clcd_code": 1,  # 映射为 2 (耕地) != 1 (建设用地)
        "clcd_mapped_class": 2,
        "class_id": 1,
        "is_train_group": True,
        "expected_transferred": False,
        "description": "低变化但 CLCD 映射类别与 2021 标注类别不一致，被拒绝转移",
    },
    "holdout_excluded": {
        "group_id": "grp_c1_07",
        "roi_id_2021": "roi_2021_c1_07",
        "expected_delta": 0.0,
        "clcd_code": 8,
        "clcd_mapped_class": 1,
        "class_id": 1,
        "is_train_group": False,
        "expected_transferred": False,
        "description": "属于独立留出组，严格排除在 CVA 训练候选池之外",
    },
}

# 四类典型 22 维特征剖面（基准值）
# 顺序: blue, green, red, nir, swir1, swir2, ndvi, savi, mndwi, ndbi, ui, bsi, ibi,
#       glcm_contrast, glcm_variance, glcm_entropy, nir_mean, nir_std, elevation_m, slope_deg, twi, river_distance_m
CLASS_FEATURE_PROFILES: dict[int, list[float]] = {
    # 1: 城镇及建设用地 - 高红/SWIR，正 NDBI，低 NDVI，较高纹理对比度
    1: [
        0.12, 0.15, 0.18, 0.22, 0.28, 0.24,
        0.10, 0.067, -0.302, 0.120, 0.120, 0.150, 0.110,
        8.5, 12.0, 3.2, 0.22, 0.05,
        480.0, 2.0, 6.5, 800.0,
    ],
    # 2: 耕地 - 中等反射，中高 NDVI，负 NDBI，平坦低坡
    2: [
        0.06, 0.10, 0.08, 0.38, 0.18, 0.10,
        0.652, 0.469, -0.286, -0.357, -0.357, -0.250, -0.300,
        2.1, 4.5, 1.8, 0.38, 0.02,
        470.0, 1.5, 8.0, 500.0,
    ],
    # 3: 林草植被 - 极高 NIR，极高 NDVI，强负 NDBI，较陡坡度与较高海拔
    3: [
        0.03, 0.07, 0.04, 0.52, 0.14, 0.06,
        0.857, 0.681, -0.333, -0.576, -0.576, -0.450, -0.500,
        4.2, 7.0, 2.5, 0.52, 0.03,
        530.0, 12.0, 5.0, 1200.0,
    ],
    # 4: 水体 - 极低 NIR/SWIR，强正 MNDWI，负 NDVI，贴近河网，平坦零坡
    4: [
        0.12, 0.10, 0.05, 0.02, 0.01, 0.01,
        -0.429, -0.079, 0.818, -0.333, -0.333, -0.600, -0.550,
        0.8, 1.2, 0.9, 0.02, 0.01,
        450.0, 0.2, 14.0, 0.0,
    ],
}


# ---------------------------------------------------------------------------
# 内部构建辅助函数
# ---------------------------------------------------------------------------

def _write_grid_jsons(grids_dir: Path) -> None:
    """写入 30m 与 15m 标准网格规格 JSON 文件。"""
    grids_dir.mkdir(parents=True, exist_ok=True)
    with open(grids_dir / "grid_30m.json", "w", encoding="utf-8") as f:
        json.dump(GRID_SPEC_30M, f, indent=2)
    with open(grids_dir / "grid_15m.json", "w", encoding="utf-8") as f:
        json.dump(GRID_SPEC_15M, f, indent=2)


def _write_boundaries_gpkg(boundaries_dir: Path) -> Path:
    """写入包含 study_area 图层的 boundaries/xindu_2021.gpkg 文件。

    研究区覆盖 30m 网格的第 2~45 行、第 2~45 列内部区域（坐标 500060..501380, 3400060..3401380）。
    """
    boundaries_dir.mkdir(parents=True, exist_ok=True)
    gpkg_path = boundaries_dir / "xindu_2021.gpkg"
    study_area_box = box(500060.0, 3400060.0, 501380.0, 3401380.0)

    gdf_study_area = gpd.GeoDataFrame(
        [
            {
                "name": "成都市新都区",
                "district_id": "510114",
                "area_km2": float(study_area_box.area / 1e6),
                "geometry": study_area_box,
            }
        ],
        crs=TARGET_CRS,
    )
    gdf_study_area.to_file(gpkg_path, layer="study_area", driver="GPKG")

    # 同时写入可选 townships 图层供跨模块兼容
    t1_box = box(500060.0, 3400060.0, 500720.0, 3401380.0)
    t2_box = box(500720.0, 3400060.0, 501380.0, 3401380.0)
    gdf_townships = gpd.GeoDataFrame(
        [
            {"name": "西街镇", "unit_id": "T01", "geometry": t1_box},
            {"name": "东街道", "unit_id": "T02", "geometry": t2_box},
        ],
        crs=TARGET_CRS,
    )
    gdf_townships.to_file(gpkg_path, layer="townships", driver="GPKG")
    return gpkg_path


def _create_spatial_rois() -> list[dict[str, Any]]:
    """生成 4 类 x 9 组 = 36 个空间标注几何及属性元数据。

    每类占一个垂直行带，9 个组沿列展开，每个 ROI 为 2x2 像元 (60m x 60m)。
    1~6 为训练组，7~9 为独立留出组。
    """
    rois: list[dict[str, Any]] = []

    # 4 类对应的行起始基准 (在 48x48 栅格中)
    class_row_bases = {
        1: 6,   # Class 1: rows 6..7
        2: 16,  # Class 2: rows 16..17
        3: 26,  # Class 3: rows 26..27
        4: 36,  # Class 4: rows 36..37
    }

    for class_id in CLASS_ORDER:
        r_start = class_row_bases[class_id]
        r_end = r_start + 2  # 2 像元高 (60m)
        y_max = 3401440.0 - r_start * 30.0
        y_min = 3401440.0 - r_end * 30.0

        for g_idx in range(9):
            group_num = g_idx + 1
            group_id = f"grp_c{class_id}_{group_num:02d}"

            c_start = 5 + g_idx * 4  # 每组间隔 2 像元
            c_end = c_start + 2     # 2 像元宽 (60m)
            x_min = 500000.0 + c_start * 30.0
            x_max = 500000.0 + c_end * 30.0

            geom = box(x_min, y_min, x_max, y_end if "y_end" in locals() else y_max)
            # 修正 ymin, ymax 正确朝向
            geom = box(x_min, min(y_min, y_max), x_max, max(y_min, y_max))

            rois.append({
                "group_id": group_id,
                "class_id": class_id,
                "group_num": group_num,
                "row_start": r_start,
                "row_end": r_end,
                "col_start": c_start,
                "col_end": c_end,
                "geometry": geom,
            })
    return rois


def _write_sample_labels(samples_root: Path, rois: list[dict[str, Any]]) -> None:
    """写入 1992 年与 2021 年两期标注矢量 GPKG 文件（图层 labels）。"""
    for year in (1992, 2021):
        year_dir = samples_root / str(year)
        year_dir.mkdir(parents=True, exist_ok=True)
        gpkg_path = year_dir / "labels.gpkg"

        records = []
        for item in rois:
            roi_id = f"roi_{year}_c{item['class_id']}_{item['group_num']:02d}"
            records.append({
                "roi_id": roi_id,
                "group_id": item["group_id"],
                "class_id": item["class_id"],
                "year": year,
                "source_id": f"manual_{year}_v1",
                "geometry": item["geometry"],
            })

        gdf = gpd.GeoDataFrame(records, crs=TARGET_CRS)
        gdf.to_file(gpkg_path, layer="labels", driver="GPKG")


def _write_rrn_and_clcd(
    processed_dir: Path,
    rois: list[dict[str, Any]],
) -> None:
    """写入 common 下的两期 RRN、共同有效掩膜，以及 reference 下的 1992 CLCD 参考。

    特别安排 CVA 的四类候选表现：
    1. low_change (grp_c1_01): delta=0.0 <= threshold, clcd=8 -> transfer
    2. threshold_tie (grp_c1_02): delta=0.05 == threshold, clcd=8 -> transfer
    3. clcd_mismatch (grp_c1_03): delta=0.0 <= threshold, clcd=1 (maps to 2 != 1) -> reject
    4. holdout_excluded (grp_c1_07): delta=0.0, clcd=8, is_holdout -> excluded
    """
    common_dir = processed_dir / "common"
    reference_dir = processed_dir / "reference"
    common_dir.mkdir(parents=True, exist_ok=True)
    reference_dir.mkdir(parents=True, exist_ok=True)

    height, width = 48, 48
    transform = from_origin(500000.0, 3401440.0, 30.0, 30.0)

    # 1. 共同有效掩膜 valid_rrn_30m.tif (1=有效, 0=区内缺测, 255=区外)
    valid_rrn = np.full((height, width), 255, dtype=np.uint8)
    valid_rrn[2:46, 2:46] = 1
    valid_rrn[5, 5] = 0  # 单点区内缺测

    # 2. 1992 RRN 栅格 (6 波段，基准 0.10)
    rrn_1992 = np.full((6, height, width), 0.10, dtype=np.float32)
    rrn_1992[:, valid_rrn != 1] = -9999.0

    # 3. 2021 RRN 栅格 (根据设计注入欧氏差异模长 delta)
    rrn_2021 = np.full((6, height, width), 0.10, dtype=np.float32)
    rrn_2021[:, valid_rrn != 1] = -9999.0

    # 4. 1992 CLCD 栅格
    clcd_1992 = np.zeros((height, width), dtype=np.uint8)
    # 按四类区域赋默认 CLCD 类别
    clcd_1992[2:13, 2:46] = 8   # Impervious -> maps to 1 (建设用地)
    clcd_1992[13:23, 2:46] = 1  # Cropland -> maps to 2 (耕地)
    clcd_1992[23:33, 2:46] = 2  # Forest -> maps to 3 (林草植被)
    clcd_1992[33:46, 2:46] = 5  # Water -> maps to 4 (水体)
    clcd_1992[valid_rrn != 1] = 0

    # 针对 24 个训练组 (96像元) 精确设计 delta 分布以使 30 百分位恰好为 0.05
    # 训练组列表映射
    group_map = {r["group_id"]: r for r in rois}

    # 各训练组像元的 delta 规划:
    # 24 像元 < 0.05:
    #   grp_c1_01: delta=0.0 (4 px) -> Candidate 1: low_change
    #   grp_c1_03: delta=0.0 (4 px) -> Candidate 3: clcd_mismatch (CLCD 改为 1)
    #   grp_c1_04: delta=0.01 (4 px)
    #   grp_c1_05: delta=0.02 (4 px)
    #   grp_c1_06: delta=0.03 (4 px)
    #   grp_c2_01: delta=0.04 (4 px)
    # 12 像元 == 0.05:
    #   grp_c1_02: delta=0.05 (4 px) -> Candidate 2: threshold_tie
    #   grp_c2_02: delta=0.05 (4 px)
    #   grp_c2_03: delta=0.05 (4 px)
    # 剩余 15 个训练组 (60 像元) >= 0.50:
    #   高变化组

    delta_assignments: dict[str, float] = {
        "grp_c1_01": 0.00,
        "grp_c1_03": 0.00,
        "grp_c1_04": 0.01,
        "grp_c1_05": 0.02,
        "grp_c1_06": 0.03,
        "grp_c2_01": 0.04,
        "grp_c1_02": 0.05,
        "grp_c2_02": 0.05,
        "grp_c2_03": 0.05,
    }

    for g_id, item in group_map.items():
        r0, r1 = item["row_start"], item["row_end"]
        c0, c1 = item["col_start"], item["col_end"]

        if g_id in TRAIN_GROUP_IDS:
            target_delta = delta_assignments.get(g_id, 0.50)
            # 通过改变 band 0 (blue) 反射率注入精确欧氏距离: delta = sqrt((0.10 + d - 0.10)^2) = d
            rrn_2021[0, r0:r1, c0:c1] = np.float32(0.10 + target_delta)
        else:
            # 留出组: grp_c1_07 为 Candidate 4: holdout_excluded (delta=0.0, clcd=8)
            rrn_2021[0, r0:r1, c0:c1] = np.float32(0.10)

    # 修改 grp_c1_03 的 CLCD 编码为 1 (耕地，映射为 2)，形成 CLCD 类别不一致
    c3_item = group_map["grp_c1_03"]
    clcd_1992[c3_item["row_start"]:c3_item["row_end"], c3_item["col_start"]:c3_item["col_end"]] = 1

    # 写入 common/valid_rrn_30m.tif
    with rasterio.open(
        common_dir / "valid_rrn_30m.tif",
        "w",
        driver="GTiff",
        height=height,
        width=width,
        count=1,
        dtype=np.uint8,
        crs=TARGET_CRS,
        transform=transform,
        nodata=255,
    ) as dst:
        dst.write(valid_rrn, 1)

    # 写入 common/rrn_1992_30m.tif 与 common/rrn_2021_30m.tif
    rrn_band_names = ("blue", "green", "red", "nir", "swir1", "swir2")
    for year, arr in [(1992, rrn_1992), (2021, rrn_2021)]:
        path = common_dir / f"rrn_{year}_30m.tif"
        with rasterio.open(
            path,
            "w",
            driver="GTiff",
            height=height,
            width=width,
            count=6,
            dtype=np.float32,
            crs=TARGET_CRS,
            transform=transform,
            nodata=-9999.0,
        ) as dst:
            dst.write(arr)
            dst.descriptions = rrn_band_names

    # 写入 reference/clcd_1992_30m.tif
    with rasterio.open(
        reference_dir / "clcd_1992_30m.tif",
        "w",
        driver="GTiff",
        height=height,
        width=width,
        count=1,
        dtype=np.uint8,
        crs=TARGET_CRS,
        transform=transform,
        nodata=0,
    ) as dst:
        dst.write(clcd_1992, 1)

    # 写入 reference/clcd_1992_mapping.json
    clcd_mapping = {
        "source_id": "CLCD_1992_V1",
        "reference_year": 1992,
        "class_map": {
            "1": 2,     # 耕地 -> 2
            "2": 3,     # 林地 -> 3
            "3": 3,     # 灌木 -> 3
            "4": 3,     # 草地 -> 3
            "5": 4,     # 水体 -> 4
            "7": None,  # 裸地 -> null (不可靠)
            "8": 1,     # 不透水面 -> 1
        },
    }
    with open(reference_dir / "clcd_1992_mapping.json", "w", encoding="utf-8") as f:
        json.dump(clcd_mapping, f, indent=2)


def _write_features_and_masks(
    processed_dir: Path,
    key: GridKey,
    rois: list[dict[str, Any]],
) -> None:
    """为指定 (year, resolution_m) 生成 features.tif, valid_features.tif 与 features.json。"""
    year = key.year
    res = key.resolution_m
    out_dir = processed_dir / str(year) / f"{res}m"
    out_dir.mkdir(parents=True, exist_ok=True)

    if res == 30:
        height, width = 48, 48
        transform = from_origin(500000.0, 3401440.0, 30.0, 30.0)
        # 有效掩膜: 区外 255，区内缺测 (5, 5) 为 0，其余为 1
        valid_mask = np.full((height, width), 255, dtype=np.uint8)
        valid_mask[2:46, 2:46] = 1
        valid_mask[5, 5] = 0

        # 行带划分
        c_bands = {
            1: slice(2, 13),
            2: slice(13, 23),
            3: slice(23, 33),
            4: slice(33, 46),
        }
    else:
        # 15m 网格 (96 x 96)
        height, width = 96, 96
        transform = from_origin(500000.0, 3401440.0, 15.0, 15.0)
        valid_mask = np.full((height, width), 255, dtype=np.uint8)
        valid_mask[4:92, 4:92] = 1
        valid_mask[10:12, 10:12] = 0  # 对应 30m 的 (5, 5)

        c_bands = {
            1: slice(4, 26),
            2: slice(26, 46),
            3: slice(46, 66),
            4: slice(66, 92),
        }

    # 构造 22 维 Float32 特征
    feat_data = np.full((22, height, width), -9999.0, dtype=np.float32)

    # 使用伪随机种子生成受控的小噪声，保持四类信号高度可分
    rng = np.random.RandomState(seed=year * 100 + res)

    for c_id, row_slice in c_bands.items():
        base_vec = np.array(CLASS_FEATURE_PROFILES[c_id], dtype=np.float32)  # shape (22,)
        # 对有效区域填充特征
        mask_sub = valid_mask[row_slice, :] == 1
        sub_h = mask_sub.shape[0]
        sub_w = mask_sub.shape[1]

        # 广播基准向量并在像元上叠加轻微受控噪声 (±1% 扰动)
        noise = rng.normal(0.0, 0.005, size=(22, sub_h, sub_w)).astype(np.float32)
        block = base_vec[:, None, None] + noise
        for b_idx in range(22):
            feat_data[b_idx, row_slice, :][mask_sub] = block[b_idx][mask_sub]

    # 确保无效像元特征固定为 -9999.0
    feat_data[:, valid_mask != 1] = -9999.0

    # 1. 写入 features.tif
    feat_path = out_dir / "features.tif"
    with rasterio.open(
        feat_path,
        "w",
        driver="GTiff",
        height=height,
        width=width,
        count=22,
        dtype=np.float32,
        crs=TARGET_CRS,
        transform=transform,
        nodata=-9999.0,
    ) as dst:
        dst.write(feat_data)
        dst.descriptions = FEATURE_NAMES

    # 2. 写入 valid_features.tif
    valid_path = out_dir / "valid_features.tif"
    with rasterio.open(
        valid_path,
        "w",
        driver="GTiff",
        height=height,
        width=width,
        count=1,
        dtype=np.uint8,
        crs=TARGET_CRS,
        transform=transform,
        nodata=255,
    ) as dst:
        dst.write(valid_mask, 1)

    # 3. 写入 features.json
    feat_meta = {
        "feature_schema_id": FEATURE_SCHEMA_ID,
        "feature_names": list(FEATURE_NAMES),
        "grid_id": f"grid_{res}m",
        "source_ids": {
            "satellite": "LT05" if year == 1992 else "LC08",
            "dem": "Copernicus_DEM_GLO30",
            "hydro": "OSM_Waterways_2021",
        },
        "radiometry": "surface_reflectance",
        "parameters": {
            "savi_l": 0.5,
            "glcm_window": 5,
            "glcm_levels": 16,
            "glcm_log": "log2",
            "nir_stats_window": 5,
            "dem_source": "Copernicus DEM GLO-30",
            "hydro_source": "OSM / HydroSHEDS",
        },
    }
    with open(out_dir / "features.json", "w", encoding="utf-8") as f:
        json.dump(feat_meta, f, indent=2)


# ---------------------------------------------------------------------------
# 公开工厂接口
# ---------------------------------------------------------------------------

def make_case(root: Path) -> ProjectContext:
    """构建完全隔离的四分类全流程测试微型数据夹具并返回运行上下文。

    在 root 目录下创建独立数据与成果目录：
    - data/processed/optimized_classification: 网格、边界、两期 30m/单期 15m 22 维特征及掩膜、RRN 及 CLCD
    - data/samples/optimized_classification: 两期每类 9 组 (6 训练 + 3 留出) 标注 GPKG
    - outputs, reports, scratch: 隔离空目录
    - configs/optimized_classification.toml: 复制全局优化分类配置

    Args:
        root (Path): 测试指定的隔离根目录路径。

    Returns:
        ProjectContext: 组装好的项目运行上下文。
    """
    root = Path(root).resolve()
    data_dir = root / "data"
    outputs_dir = root / "outputs"
    reports_dir = root / "reports"
    scratch_dir = root / "scratch"
    configs_dir = root / "configs"

    for d in (data_dir, outputs_dir, reports_dir, scratch_dir, configs_dir):
        d.mkdir(parents=True, exist_ok=True)

    processed_dir = data_dir / "processed" / "optimized_classification"
    samples_dir = data_dir / "samples" / "optimized_classification"

    # 1. 生成 30m 与 15m 网格元数据
    _write_grid_jsons(processed_dir / "grids")

    # 2. 生成边界 boundaries/xindu_2021.gpkg
    _write_boundaries_gpkg(processed_dir / "boundaries")

    # 3. 生成 36 个空间地块组几何
    rois = _create_spatial_rois()

    # 4. 生成两期 labels.gpkg (图层 labels)
    _write_sample_labels(samples_dir, rois)

    # 5. 生成 common RRN 与 reference CLCD
    _write_rrn_and_clcd(processed_dir, rois)

    # 6. 生成三个目标规格的 22 维特征栅格、掩膜与元数据
    for key in (GridKey(1992, 30), GridKey(2021, 30), GridKey(2021, 15)):
        _write_features_and_masks(processed_dir, key, rois)

    # 7. 复制并加载优化分类 TOML 配置
    repo_config_path = Path(__file__).resolve().parents[2] / "configs" / "optimized_classification.toml"
    target_config_path = configs_dir / "optimized_classification.toml"
    if repo_config_path.is_file():
        shutil.copy2(repo_config_path, target_config_path)
    else:
        # 若原路径不存在则使用契约内部默认加载器
        pass

    loaded_config = load_optimized_config(target_config_path)

    return ProjectContext(
        root=root,
        data=data_dir,
        outputs=outputs_dir,
        reports=reports_dir,
        scratch=scratch_dir,
        config=loaded_config,
    )
