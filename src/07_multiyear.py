"""多期扩展分析入口：地表温度热岛（LST/SUHI）。

用法（仓库根目录，先执行 . .\\activate-rs-city.ps1）：

    python -B src/07_multiyear.py --step lst --years 1992 2021
    python -B src/07_multiyear.py --step all

当前完成的步骤：``lst``、``trajectory``、``detector``（多期地理探测器）。
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from rs_urban.config import add_common_args, load_context


def main(argv=None):
    parser = argparse.ArgumentParser(description="多期扩展分析（LST 热岛 / 轨迹 / 多期探测器）")
    add_common_args(parser)
    parser.add_argument("--step", choices=["lst", "trajectory", "detector", "all"], default="lst")
    parser.add_argument("--years", type=int, nargs="+", help="缺省使用 project.toml 的 years")
    args = parser.parse_args(argv)

    ctx = load_context(args.config, args.env_file)
    declared = list(ctx.config.get("multiyear_years") or ctx.config["years"])
    years = args.years or declared
    undeclared = set(years) - set(declared)
    if undeclared:
        parser.error(f"年份未在 project.toml 的 multiyear_years 声明：{sorted(undeclared)}")

    outcomes = []
    if args.step in ("lst", "all"):
        from rs_urban.multiyear.lst import build_lst

        for year in years:
            summary = build_lst(ctx, year)
            outcomes.append({"step": "lst", "year": year, "status": "ok",
                             "suhi_c": summary["suhi_c"], "report": summary["report"]})
            print(f"lst {year}: urban {summary['urban_mean_c']} °C / rural {summary['rural_mean_c']} °C "
                  f"/ SUHI {summary['suhi_c']} °C -> {summary['report']}")

    if args.step in ("trajectory", "all"):
        from rs_urban.multiyear.trajectory import run_trajectory

        present = [y for y in years
                   if (ctx.outputs / "rasters" / f"lulc_{y}_final_30m.tif").exists()]
        report = run_trajectory(ctx, present)
        outcomes.append({"step": "trajectory", "years": report["years"], "status": "ok",
                         "intervals": len(report["intervals"]), "report": report["report"]})
        print(f"trajectory: {len(report['years'])} 期 / {len(report['intervals'])} 个时段 -> {report['report']}")

    if args.step in ("detector", "all"):
        from rs_urban.multiyear.detector import run_detector

        present = [y for y in years
                   if (ctx.outputs / "rasters" / f"lulc_{y}_final_30m.tif").exists()]
        report = run_detector(ctx, present)
        outcomes.append({"step": "detector", "years": report["years"], "status": "ok",
                         "periods": len(report["periods"]), "report": report["report"]})
        print(f"detector: {len(report['periods'])} 个时段 -> {report['report']}")

    # 汇总多期热岛结果，便于前端与报告直接读取。
    if args.step in ("lst", "all"):
        summary_path = ctx.reports / "bcd" / "lst_summary.json"
        rows = []
        for year in years:
            path = ctx.reports / "bcd" / f"lst_{year}.json"
            if path.exists():
                data = json.loads(path.read_text(encoding="utf-8"))
                rows.append({key: data.get(key) for key in
                             ("year", "scene", "suhi_c", "urban_mean_c", "rural_mean_c",
                              "urban_hot_fraction_1p5sd", "lst_raster")})
        summary_path.write_text(json.dumps({"years": rows}, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"summary: {summary_path.relative_to(ctx.root)}")

    for item in outcomes:
        if item["status"] != "ok":
            return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())