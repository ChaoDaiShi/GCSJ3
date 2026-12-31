"""提供四分类数据结构与流程入口，允许评价工具单独读取数据定义。"""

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
    """实际执行命令时才导入训练模块，返回分类流水线的退出码。"""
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
