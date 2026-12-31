"""约定四类编码、特征列序及样本、对象、模型之间传递的文件。"""

from __future__ import annotations

import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, ClassVar


@dataclass(frozen=True)
class GridKey:
    """用观测年与像元边长（米）标识一套分类网格。"""

    year: int
    resolution_m: int

    SUPPORTED_KEYS: ClassVar[frozenset[tuple[int, int]]] = frozenset(
        {
            (1992, 30),
            (2021, 30),
            (2021, 15),
        }
    )

    def __post_init__(self) -> None:
        """检查当前年与像元大小是否在实验设计中配对。"""
        if (self.year, self.resolution_m) not in self.SUPPORTED_KEYS:
            supported = sorted(self.SUPPORTED_KEYS)
            raise ValueError(
                f"Unsupported GridKey: ({self.year}, {self.resolution_m}). "
                f"Allowed combinations are: {supported}"
            )

    def __iter__(self):
        """允许调用方依次取出观测年和分辨率。"""
        yield self.year
        yield self.resolution_m

    def __eq__(self, other: Any) -> bool:
        """只要两个分量都相同，网格键与对应元组就相等。"""
        if isinstance(other, GridKey):
            return self.year == other.year and self.resolution_m == other.resolution_m
        if isinstance(other, tuple) and len(other) == 2:
            return (self.year, self.resolution_m) == other
        return False

    def __hash__(self) -> int:
        """让相等的网格键和元组在字典中定位到同一项。"""
        return hash((self.year, self.resolution_m))

    def __repr__(self) -> str:
        """显示两个具名分量，便于区分同年的不同分辨率。"""
        return f"GridKey(year={self.year}, resolution_m={self.resolution_m})"


CLASS_ORDER: tuple[int, ...] = (1, 2, 3, 4)

CLASS_NAMES: dict[int, str] = {
    1: "城镇及建设用地",
    2: "耕地",
    3: "林草植被",
    4: "水体",
}

FEATURE_SCHEMA_ID: str = "xindu_f22_v1"

FEATURE_NAMES: tuple[str, ...] = (
    "blue",
    "green",
    "red",
    "nir",
    "swir1",
    "swir2",
    "ndvi",
    "savi",
    "mndwi",
    "ndbi",
    "ui",
    "bsi",
    "ibi",
    "glcm_contrast",
    "glcm_variance",
    "glcm_entropy",
    "nir_mean",
    "nir_std",
    "elevation_m",
    "slope_deg",
    "twi",
    "river_distance_m",
)


@dataclass
class Inputs:
    """同一网格上的特征栅格、有效范围、网格定义和特征来源记录。"""

    key: GridKey
    features: Path
    valid_mask: Path
    grid: Path
    metadata: Path

    def __post_init__(self) -> None:
        """将输入的二元组解析成网格键，并整理文件路径。"""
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
    """训练阶段只传递带标签的训练行和用于排除留出区的空间掩膜。"""

    train_csv: Path
    # 掩膜只传递留出位置，训练对象筛选不需要读取留出集的类别答案。
    holdout_mask: Path

    def __post_init__(self) -> None:
        """将样本表与留出范围转换为可直接读取的路径。"""
        self.train_csv = Path(self.train_csv)
        self.holdout_mask = Path(self.holdout_mask)


@dataclass
class ObjectFiles:
    """用对象编号关联分割图、全景特征行和可用于拟合的标注子集。"""

    segments: Path
    # 全景表用于制图，下一项训练表只包含能确定地类和空间组的对象。
    features_csv: Path
    train_csv: Path

    def __post_init__(self) -> None:
        """把分割结果与两份对象表的位置统一为 Path。"""
        self.segments = Path(self.segments)
        self.features_csv = Path(self.features_csv)
        self.train_csv = Path(self.train_csv)


@dataclass
class StackingFiles:
    """保存两层分类器、训练条件和供空间推理使用的逐像元概率。"""

    model: Path
    metadata: Path
    probabilities: Path

    def __post_init__(self) -> None:
        """将三项训练产物的文件位置转换为 Path。"""
        self.model = Path(self.model)
        self.metadata = Path(self.metadata)
        self.probabilities = Path(self.probabilities)


def load_optimized_config(path: Path | str | None = None) -> dict[str, Any]:
    """读取指定的优化分类配置，省略位置时使用项目配置文件。"""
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
    """用小规模推理检查外部 CRF 扩展是否可用，返回探测结果供批次记录。"""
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

        probs = np.full((n_classes, n_nodes), 0.25, dtype=np.float32)
        unary = -np.log(probs).astype(np.float32)
        d.setUnaryEnergy(np.ascontiguousarray(unary))

        feats = np.array(
            [[0.0, 1.0, 0.0, 1.0], [0.0, 0.0, 1.0, 1.0]],
            dtype=np.float32,
        )
        d.addPairwiseEnergy(feats, compat=3.0)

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
