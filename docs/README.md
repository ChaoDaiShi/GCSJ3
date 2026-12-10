# 文档导航

## 运行与开发

| 要做什么 | 文档 |
| --- | --- |
| 安装环境、激活 Python | [F 盘环境与锁文件](14-project-environment.md) · [环境变量与 QGIS 隔离](02-environment.md) |
| 找代码、命令和测试 | [源码入口](../src/README.md) · [专项工具](../tools/README.md) · [测试索引](../tests/README.md) |
| 准备、登记或回退数据 | [数据目录](01-data-layout.md) · [数据使用与回退](08-data-usage-and-rollback.md) · [待核验资料](15-required-original-data.md) |
| 打开成果前端、核对接口 | [前端运行和发布](../web/README.md) · [成果 API v1](08-backend-api.md) · [两方法对比契约](../web/docs/method-comparison.md) |
| 打开 QGIS、制作地图 | [QGIS 工程指南](qgis-development-guide.md) · [QGIS 工作包](qgis-wbs-packages.md) |

## 分类与分析

| 主题 | 文档 |
| --- | --- |
| 数据口径与验收 | [公共数据和接口契约](03-contracts.md) · [验收矩阵](04-acceptance.md) · [技术决策和来源](05-decisions-and-sources.md) |
| 优化算法与结果 | [分类算法、实景对照和采纳范围](17-classification-comparison.md) · [公开 DEM/河网与 22 维特征](16-terrain-hydro-sources.md) |
| 先做标签的不透水面实验 | [两期弱标签、冻结盲审、RF／XGBoost 与冬夏对照](18-impervious-label-first.md) |
| 专题分析 | [B/C/D 命令与分析口径](12-bcd-workflow.md) |
| 标注样本 | [四类判读](labeling-guide.md) · [QGIS 标注](09-sample-annotation-sop.md) · [ArcGIS 标注](09b-sample-annotation-arcgis.md) · [候选复核](10-candidate-review-sop.md) · [64 组作业单](11-manual-annotation-worksheet.md) |
| 1992 年人工重标 | [两期重标手册](09c-manual-annotation-summer-2026-11.md) · [1992 年判读速查](09d-1992-annotation-guide.md) |
| 整理交付 | [报告结构](report-template.md) · [本机报告目录](../reports/README.md) |

## 历史记录

- [变更记录](changes/)按日期保留分类、特征、全色融合、样本和 B/C/D 实施的决策与证据。旧记录中的数据缺口和测试数字以记录日期为准。
- [基线算法报告](07-algorithm-report.md)、[边界补充说明](boundary-supplement-2026-10-29.md)和[交付接入记录](13-delivery-integration.md)用于追溯旧结论及其输入。
- [初始化记录](06-initialization.md)、[首版设计](superpowers/specs/2026-10-14-first-release-design.md)和[各阶段计划](superpowers/plans/)用于追溯任务安排。当前操作入口以上方两节为准。
