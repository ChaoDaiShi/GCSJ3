"""迁移分类入口：为新增年份生成 lulc 栅格（供多期轨迹/LST/探测器使用）。

用法：
  python src/08_transfer.py --config configs/project.toml --env-file .env --source-model-year 1992 --years 2000 2005 2010
  python src/08_transfer.py --config configs/project.toml --env-file .env --source-model-year 2021 --years 2015
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from rs_urban.config import add_common_args, load_context
from rs_urban.multiyear.transfer import run_transfer


def main() -> int:
    parser = argparse.ArgumentParser(description="用已有年份模型迁移分类新增年份影像。")
    add_common_args(parser)
    parser.add_argument("--source-model-year", type=int, required=True, help="提供模型的目标年份（1992 或 2021）")
    parser.add_argument("--years", type=int, nargs="+", required=True, help="待迁移分类的年份列表")
    args = parser.parse_args()

    ctx = load_context(args.config, args.env_file)
    for year in args.years:
        print(f"[INFO] transfer classification {args.source_model_year} -> {year}")
        report = run_transfer(ctx, args.source_model_year, year)
        print(f"[SUCCESS] {year}: {report['class_areas_km2']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())