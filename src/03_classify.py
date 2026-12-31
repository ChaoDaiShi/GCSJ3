"""按指定年份训练基线随机森林，并对有效像元生成原始土地覆盖分类图。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from rs_urban.config import add_common_args, load_context
from rs_urban.classify import train_predict


def main(argv: list[str] | None = None) -> int:
    """解析年份和配置文件，调用基线训练入口并报告产物位置。"""
    parser = argparse.ArgumentParser(
        description="训练随机森林分类器并基于滑动窗口预测整景原始土地利用/覆盖（LULC）栅格。"
    )
    add_common_args(parser)
    parser.add_argument(
        "--year",
        type=int,
        required=True,
        help="待分类的目标年份（例如 1992 或 2021）",
    )

    args = parser.parse_args(argv)

    ctx = load_context(config_path=args.config, env_file=args.env_file)
    result = train_predict(ctx=ctx, year=args.year)

    print(f"Classification completed successfully for year {result.year}")
    print(f"  Model saved to: {result.model}")
    print(f"  Raw raster saved to: {result.raw}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
