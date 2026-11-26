"""新都区四类优化分类公共契约与核心数据结构定义模块。

依据 2026-11-10 优化分类并发开发计划 (C00 契约冻结)，固定四类分类任务的类别编码、
22 维统一特征列表、支持的网格分辨率键 (GridKey) 以及跨阶段交接的数据容器。
"""

from __future__ import annotations

import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, ClassVar


@dataclass(frozen=True)
class GridKey:
    """网格规格标识符，唯一确定特定年份与地面分辨率的处理单元。

    根据契约规定，仅允许以下三种组合：
    - (1992, 30): 1992 年 30 m 公共网格
    - (2021, 30): 2021 年 30 m 公共网格
    - (2021, 15): 2021 年 15 m 空间网格

    Attributes:
        year (int): 影像观测年份。
        resolution_m (int): 像元地面分辨率（米）。
    """

    year: int  # 影像观测年份，不是数据发布年份。
    resolution_m: int  # 该网格的像元边长，单位米。

    # 类属性，所有实例共用；只允许两期 30 m 与 2021 年 15 m。
    SUPPORTED_KEYS: ClassVar[frozenset[tuple[int, int]]] = frozenset(
        {
            (1992, 30),
            (2021, 30),
            (2021, 15),
        }
    )

    def __post_init__(self) -> None:
        if (self.year, self.resolution_m) not in self.SUPPORTED_KEYS:
            supported = sorted(self.SUPPORTED_KEYS)
            raise ValueError(
                f"Unsupported GridKey: ({self.year}, {self.resolution_m}). "
                f"Allowed combinations are: {supported}"
            )

    def __iter__(self):
        yield self.year
        yield self.resolution_m

    def __eq__(self, other: Any) -> bool:
        if isinstance(other, GridKey):
            return self.year == other.year and self.resolution_m == other.resolution_m
        if isinstance(other, tuple) and len(other) == 2:
            return (self.year, self.resolution_m) == other
        return False

    def __hash__(self) -> int:
        return hash((self.year, self.resolution_m))

    def __repr__(self) -> str:
        return f"GridKey(year={self.year}, resolution_m={self.resolution_m})"


# 固定四分类类别顺序与中文标准名称
CLASS_ORDER: tuple[int, ...] = (1, 2, 3, 4)

CLASS_NAMES: dict[int, str] = {
    1: "城镇及建设用地",
    2: "耕地",
    3: "林草植被",
    4: "水体",
}

# 优化分类 22 维统一特征模式定义
FEATURE_SCHEMA_ID: str = "xindu_f22_v1"

FEATURE_NAMES: tuple[str, ...] = (
    # 1–6: 校准反射率波段 (6)
    "blue",  # 蓝光反射率，参与裸土指数 BSI。
    "green",  # 绿光反射率，也是 MNDWI 的输入。
    "red",  # 红光反射率，与近红外配合衡量植被。
    "nir",  # 近红外反射率，对植被敏感，也用于纹理计算。
    "swir1",  # 短波红外 1 反射率，参与 MNDWI 和 NDBI。
    "swir2",  # 短波红外 2 反射率，参与城市指数 UI。
    # 7–13: 七种光谱指数 (7)
    "ndvi",  # 归一化植被指数，比较近红外与红光。
    "savi",  # 土壤调节植被指数，减少裸土背景的影响。
    "mndwi",  # 改进归一化水体指数，比较绿光与短波红外 1。
    "ndbi",  # 归一化建筑指数，比较短波红外 1 与近红外。
    "ui",  # 城市指数，比较短波红外 2 与近红外。
    "bsi",  # 裸土指数，使用短波红外 1、红光、近红外和蓝光。
    "ibi",  # 基于指数的建筑指数，组合光谱比值以增强建设用地信号。
    # 14–16: NIR 灰度共生矩阵 (GLCM) 纹理特征 (3)
    "glcm_contrast",  # 相邻近红外像元灰度差异的强弱。
    "glcm_variance",  # 局部共生矩阵的边缘灰度分布方差。
    "glcm_entropy",  # 局部近红外灰度组合的复杂程度，使用以 2 为底的熵。
    # 17–18: NIR 5x5 窗口空间统计特征 (2)
    "nir_mean",  # 5×5 邻域内有效像元的近红外平均值。
    "nir_std",  # 同一邻域内有效像元近红外反射率的总体标准差。
    # 19–22: 地形与水文空间特征 (4)
    "elevation_m",  # DEM 高程，单位米。
    "slope_deg",  # 由 DEM 得到的坡度，单位度。
    "twi",  # 地形湿度指数，描述地形导致的潜在汇水倾向。
    "river_distance_m",  # 到最近河网线的平面距离，单位米。
)


@dataclass
class Inputs:
    """阶段 C02（输入接入）输出的上游网格交接契约容器。

    Attributes:
        key (GridKey): 网格年份与分辨率标识。
        features (Path): 22 波段特征栅格 (GeoTIFF, Float32, NoData -9999)。
        valid_mask (Path): 特征有效像元掩膜栅格 (GeoTIFF, Byte, 1=有效, 0=区内缺测, 255=区外)。
        grid (Path): 标准网格规格元数据 JSON 路径。
        metadata (Path): 特征生产参数与来源登记 features.json 路径。
    """

    key: GridKey  # 指定当前读取的年份和分辨率。
    features: Path  # 按 FEATURE_NAMES 排列的 22 波段影像特征。
    valid_mask: Path  # 1 有效，0 区内缺测，255 区外。
    grid: Path  # 网格规格：投影、分辨率、范围、仿射参数和宽高。
    metadata: Path  # 特征说明：编号、波段名、来源和计算参数。

    def __post_init__(self) -> None:
        if not isinstance(self.key, GridKey):
            if isinstance(self.key, tuple) and len(self.key) == 2:
                self.key = GridKey(*self.key)
            else:
                raise TypeError(f"key must be a GridKey, got {type(self.key)}")
        self.features = Path(self.features)
        self.valid_mask = Path(self.valid_mask)
        self.grid = Path(self.grid)
        self.metadata = Path(self.metadata)


@dataclass
class SampleFiles:
    """阶段 C03（样本工程与迁移）向模型训练阶段交付的文件容器。

    Attributes:
        train_csv (Path): 像元级训练样本表 (train_pixels.csv)。
        holdout_mask (Path): 无类别留出验证地块掩膜 (holdout_mask.tif, 1=留出地块足迹, 0=其他)。
    """

    train_csv: Path  # 带地类和空间组的训练像元表。
    holdout_mask: Path  # 留出地块的空间足迹，只用于排除相接对象，不含真值标签。

    def __post_init__(self) -> None:
        self.train_csv = Path(self.train_csv)
        self.holdout_mask = Path(self.holdout_mask)


@dataclass
class ObjectFiles:
    """阶段 C04（SLIC 分割与对象建模）输出的对象级数据容器。

    Attributes:
        segments (Path): SLIC 分割对象栅格 (segments.tif, UInt32, 区外 0)。
        features_csv (Path): 全区有效对象 22 维均值特征表 (object_features.csv)。
        train_csv (Path): 筛选后用于 Stacking 训练的纯净对象特征表 (train_objects.csv)。
    """

    segments: Path  # 每个有效像元所属的 SLIC 对象编号，0 为背景。
    features_csv: Path  # 供整景预测的对象均值，含训练对象和未标注对象。
    train_csv: Path  # 已匹配训练真值与空间组、经过隔离筛选的对象表。

    def __post_init__(self) -> None:
        self.segments = Path(self.segments)
        self.features_csv = Path(self.features_csv)
        self.train_csv = Path(self.train_csv)


@dataclass
class StackingFiles:
    """阶段 C06（Stacking 集成模型）输出的模型产物与概率栅格容器。

    Attributes:
        model (Path): 持久化的 Stacking 分类器模型文件 (model.joblib)。
        metadata (Path): 模型参数、折信息及依赖版本登记 JSON (model.json)。
        probabilities (Path): 4 波段四分类后验概率栅格 (probabilities.tif, Float32, NoData -9999)。
    """

    model: Path  # 序列化的基模型和元模型。
    metadata: Path  # 训练参数、空间折信息和依赖版本。
    probabilities: Path  # 按类别编码顺序记录每像元四类概率，供 DenseCRF 读取。

    def __post_init__(self) -> None:
        self.model = Path(self.model)
        self.metadata = Path(self.metadata)
        self.probabilities = Path(self.probabilities)


def load_optimized_config(path: Path | str | None = None) -> dict[str, Any]:
    """加载并解析优化版土地覆盖分类配置文件 (optimized_classification.toml)。

    Args:
        path: 配置文件路径。若未显式指定，将自动在当前工作目录及项目预设路径查找。

    Returns:
        dict[str, Any]: 解析后的全局配置字典。

    Raises:
        FileNotFoundError: 当配置文件不存在时。
    """
    if path is not None:
        config_path = Path(path)
    else:
        candidates = [
            Path("configs/optimized_classification.toml"),
            Path(__file__).resolve().parents[3] / "configs" / "optimized_classification.toml",
        ]
        config_path = next((p for p in candidates if p.is_file()), candidates[0])

    if not config_path.is_file():
        raise FileNotFoundError(f"Optimized configuration file not found: {config_path.resolve()}")

    with open(config_path, "rb") as f:
        return tomllib.load(f)


def probe_densecrf() -> dict[str, Any]:
    """运行 4 节点、4 类的 DenseCRF 最小推断探针，用于环境核验与门槛诊断 (G0/G2)。

    Returns:
        dict[str, Any]: 包含执行状态、解释器、推断形状及校验布尔值的诊断字典。
    """
    probe_info: dict[str, Any] = {
        "executable": sys.executable,
        "python_version": sys.version,
        "available": False,
        "status": "not_run",
        "details": {},
    }
    try:
        import pydensecrf.densecrf as dcrf
        import numpy as np
    except ImportError as exc:
        probe_info["status"] = "blocked_environment"
        probe_info["error"] = str(exc)
        return probe_info

    try:
        n_nodes = 4
        n_classes = 4
        d = dcrf.DenseCRF(n_nodes, n_classes)

        # 构造简单的一元能量项: -log(P)，shape: (n_classes, n_nodes)
        probs = np.full((n_classes, n_nodes), 0.25, dtype=np.float32)
        unary = -np.log(probs).astype(np.float32)
        d.setUnaryEnergy(np.ascontiguousarray(unary))

        # 构造二维成对空间能量特征
        feats = np.array(
            [[0.0, 1.0, 0.0, 1.0], [0.0, 0.0, 1.0, 1.0]],
            dtype=np.float32,
        )
        d.addPairwiseEnergy(feats, compat=3.0)

        # 运行 5 次迭代推断
        q = d.inference(5)
        q_arr = np.array(q).reshape((n_classes, n_nodes))
        col_sums = q_arr.sum(axis=0)

        probe_info["available"] = True
        probe_info["status"] = "passed"
        probe_info["details"] = {
            "shape": list(q_arr.shape),
            "finite": bool(np.all(np.isfinite(q_arr))),
            "col_sums_approx_one": bool(np.allclose(col_sums, 1.0, atol=1e-3)),
        }
        return probe_info
    except Exception as exc:
        probe_info["status"] = "failed"
        probe_info["error"] = str(exc)
        return probe_info
