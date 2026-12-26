"""新都区四类优化遥感分类流水线 (xindu_optimized_4class)。

本包实现了基于对象特征提取、SLIC 超像素分割、多模型 Stacking 集成分类以及
DenseCRF 空间-光谱条件随机场后处理的优化分类算法体系。
"""

from __future__ import annotations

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
from rs_urban.optimized_classification.inputs import load_inputs
from rs_urban.optimized_classification.samples import (
    build_pixel_samples,
    freeze_split,
)


def main(argv: list[str] | None = None) -> int:
    """只在运行训练流水线时加载模型依赖，网页精度对照仅需契约与评价函数。"""
    from rs_urban.optimized_classification.__main__ import main as run_pipeline

    return run_pipeline(argv)


__all__ = [
    "CLASS_NAMES",
    "CLASS_ORDER",
    "FEATURE_NAMES",
    "FEATURE_SCHEMA_ID",
    "GridKey",
    "Inputs",
    "ObjectFiles",
    "SampleFiles",
    "StackingFiles",
    "build_pixel_samples",
    "freeze_split",
    "load_inputs",
    "load_optimized_config",
    "main",
    "probe_densecrf",
]
