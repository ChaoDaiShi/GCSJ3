# 工程实践 3：新都区遥感分类与城市扩张分析（1992—2021）

项目使用 1992 年 Landsat 5 TM 和 2021 年 Landsat 8 OLI 影像，识别建设用地、耕地、林草植被和水体，计算全区及 9 个街镇的建设用地变化。跨期统计使用 EPSG:32648、30 m 公共网格和两期共同有效范围。2021 年 15 m 产品只用于单年对照。

## 运行项目

在仓库根目录激活 [F 盘项目环境](docs/14-project-environment.md)：

```powershell
. .\activate-rs-city.ps1
python -B -m pytest -q
```

初次配置先按环境指南执行 [安装脚本](setup-environment.ps1)。Git 不包含本机原始影像、样本及生成成果。项目所需目录和登记方式见 [数据目录](docs/01-data-layout.md)。

**看现有成果：** 已有本地发布文件时，直接启动页面。若页面提示成果未发布，且本机已有 `xindu-manual-20261123` 批次，可在已激活环境的仓库根目录执行 `python -B tools/web/export_web_results.py`，从现有成果重新导出，不涉及训练。

```powershell
Set-Location web
$env:npm_config_cache = 'F:\rs-tools\cache\npm'
npm.cmd ci      # 初次安装或锁文件更新时执行
npm.cmd run dev
```

访问 `http://localhost:5173/`。地图、专题分析和下载读取 `web/public/api/v1/` 的静态数据。两套发布命令、所需输入和输出目录见 [前端说明](web/README.md)。

## 目录分层

| 大类 | 小类 |
| --- | --- |
| `src/` 计算 | 编号脚本是运行入口；`rs_urban/` 实现基线与分析，`rs_urban/optimized_classification/` 实现优化分类。 |
| `tools/` 专项工具 | 影像、样本、特征、分类对照、交付、网页成果；继续按校正、候选、标注等用途细分，见 [专项工具目录](tools/README.md)。 |
| `web/` 展示 | `src/views/` 页面、`src/components/` 组件、`src/services/` 请求、`docs/` 接口说明。 |
| `qgis/` 制图 | `scripts/` 工程与出图、`tools/` 标注辅助、`styles/` 样式、`layouts/` 布局、`forms/` 表单。 |
| `data/`、`outputs/`、`reports/` | 输入分原始、中间和处理数据；输出与报告按产品、评价、专题和发布批次组织。 |
| `tests/`、`docs/` | 测试按单元、集成、优化分类、QGIS、验收组织；文档区分当前说明、历史变更与阶段计划。 |

## 选择运行入口

| 任务 | 从哪里开始 | 口径 |
| --- | --- | --- |
| 复现原交付 | [五阶段 CLI](src/README.md#基线流程) | 19 维像元特征、分年随机森林、Sieve 去噪；保留为项目参照。 |
| 查看或复现新分类方法 | [优化分类入口](src/README.md#优化分类) · [算法与实景对照](docs/17-classification-comparison.md) | SLIC 分割、RF / LightGBM / CatBoost 的 Stacking 与 DenseCRF。优化版使用 22 维输入，两个 30 m 年份进入并列扩张分析。 |
| 优先解决不透水面误报 | [标签优先的二分类实验](docs/18-impervious-label-first.md) | 独立样本与结果批次；先冻结空间留出，再比较 RF 与 XGBoost。 |
| 检查输入或运行专题分析 | `python -B src/06_bcd.py --step check` · [B/C/D 操作说明](docs/12-bcd-workflow.md) | 包含分类实验、街镇变化、多维扩张、驱动因素和制图。 |
| 打开 GIS 工程 | [QGIS 工程入口](qgis/README.md) · [QGIS 指南](docs/qgis-development-guide.md) | 使用 QGIS 3.44 LTR；图层能否加载取决于本机是否有对应成果。 |
| 导出网页成果、维护样本或生成报告 | [专项工具](tools/README.md) | 按使用目的选择脚本；完整成果与本机数据存放在 `outputs/`、`reports/`、`data/`。 |

## 解读成果

实景对照已完成两期 30 m 分类与同范围面积对比。新算法在 2021 年 30 m 的表现较好，1992 年加 DenseCRF 后建设用地识别变差，因此保留基线与优化版并列。当前精度来自内部空间留出，外部独立验证仍需补充；15 m 耕地识别、1992 年耕地与林草混淆均限制对应结论。查看 [对照指标及采纳范围](docs/17-classification-comparison.md) 和 [待核验资料](docs/15-required-original-data.md)。

代码、数据、测试和历史材料的完整入口见 [文档导航](docs/README.md)。
