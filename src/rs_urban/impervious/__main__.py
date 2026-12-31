"""用 prepare 创建固定样本批次，用 run 在该批次上比较两期不透水面模型。"""

import argparse
import json
from pathlib import Path
import tomllib

from rs_urban.config import add_common_args, load_context

from .workflow import prepare, run


def main():
    """读取命令行中的批次路径和项目配置，调用样本准备或训练流程。"""
    parser = argparse.ArgumentParser(description=__doc__)
    add_common_args(parser)
    parser.add_argument("step", choices=("prepare", "run"))
    parser.add_argument("--batch", required=True, type=Path, help="标签与冻结批次目录")
    parser.add_argument("--profile", type=Path, default=Path("configs/impervious.toml"))
    parser.add_argument("--output", type=Path, help="run 的新成果目录")
    parser.add_argument("--review", type=Path, help="含已判读标签的 review_points.gpkg 副本")
    args = parser.parse_args()
    if args.step == "run" and args.output is None:
        parser.error("run 需要 --output")
    ctx = load_context(args.config, args.env_file)
    if args.step == "prepare":
        cfg = tomllib.loads(args.profile.read_text(encoding="utf-8"))
        result = prepare(ctx.data, args.batch, cfg)
        print(json.dumps({name: result[name] for name in
                         ("coverage", "joint_coverage", "by_year", "holdout_n", "holdout_blocks")},
                         ensure_ascii=False, indent=2))
    else:
        print(json.dumps(run(ctx.data, args.batch, args.output, args.review),
                         ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
