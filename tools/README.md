# 专项工具目录

从仓库根目录激活 `. .\activate-rs-city.ps1`，再用 `python -B tools/大类/小类/脚本.py` 运行。网页工具直接运行 `tools/web/` 下的脚本。基线与优化分类的正式入口见 [源码索引](../src/README.md)。

| 大类 | 小类 | 脚本与用途 |
| --- | --- | --- |
| `imagery/` 影像 | `preview/` 预览 | [真彩色](imagery/preview/make_truecolor.py)、[合成影像](imagery/preview/make_composites.py)、[合成对照图](imagery/preview/render_composite_compare.py)。 |
| `imagery/` 影像 | `calibration/` 辐射校正 | [PIF 两期一致性](imagery/calibration/pif_radiometric_check.py)、[定标与大气校正对照](imagery/calibration/self_radiometric_correction.py)。 |
| `samples/` 样本 | `annotation/` 人工标注 | [准备优化版样本](samples/annotation/prepare_optimized_manual_samples.py)、[校验](samples/annotation/validate_annotations.py)、[导入](samples/annotation/import_annotations.py)、[重叠处理](samples/annotation/resolve_annotation_overlaps.py)。 |
| `samples/` 样本 | `candidates/` 候选面 | [生成样本候选](samples/candidates/make_sample_candidates.py)、[生成逐类候选](samples/candidates/make_class_candidates.py)、[生成城镇候选](samples/candidates/make_urban_candidates.py)；确认后才使用 [逐类写回](samples/candidates/apply_class_candidates.py) 或 [城镇写回](samples/candidates/apply_urban_candidates.py)。 |
| `features/` 特征 | `terrain_hydro/` 地形水文 | [准备地形水文输入](features/terrain_hydro/prepare_terrain_hydro_sources.py)，数据来源、配准和后续命令见 [22 维交接](../docs/16-terrain-hydro-sources.md)。 |
| `classification/` 分类对照 | `compare_15m/` 单年对照 | [2021 年 15 m 分类](classification/compare_15m/classify_2021_15m.py)与[对照制图](classification/compare_15m/render_15m_compare.py)，用于复现单年展示。 |
| `classification/` 分类对照 | `three_class/` 敏感性 | [合并耕地与林草](classification/three_class/merge_three_class.py)、[三类制图](classification/three_class/render_3class_maps.py)，用于复现 [1992 年分类敏感性](../docs/changes/2026-11-10-1992-class23-anomaly.md)。 |
| `delivery/` 交付 | `reports/` 报告 | [基线报告](delivery/reports/build_report_docx.py)、[标注指南](delivery/reports/build_annotation_guide_docx.py)、[报告补图](delivery/reports/make_report_extras.py)。 |
| `delivery/` 交付 | `package/` 打包 | [2026-11-10 交付包脚本](delivery/package/build_delivery_package.py)，按固定批次日期和清单打包。 |
| `web/` 网页成果 | 发布、复核、专题计算 | 见下表。 |

候选与人工标注的使用顺序见 [样本复核手册](../docs/10-candidate-review-sop.md)。三类和 15 m 对照、旧交付打包保留作历史复现。

## 网页成果

| 文件 | 用途 |
| --- | --- |
| [web/export_web_results.py](web/export_web_results.py) | 从已有实景批次导出 API 清单、专题、图件和报告。默认写入 `web/public/api/v1/`；用 `--out` 可导出到独立目录。 |
| [web/audit_web_batch.py](web/audit_web_batch.py) | 重算 18/22 维消融和 CRF 前后对照，会执行训练并更新本机批次中的复核结果。 |
| [web/web_analysis.py](web/web_analysis.py) | 导出脚本调用的专题计算，涵盖地类转移、暴露、景观和驱动分析。 |

发布与启动见 [前端说明](../web/README.md)。
