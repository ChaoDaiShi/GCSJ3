# 测试索引

在仓库根目录运行：

```powershell
. .\activate-rs-city.ps1
python -B -m pytest -q
```

| 目录 | 检查内容 |
| --- | --- |
| `unit/` | 公共契约、分类与分析算法的单项行为。 |
| `fixtures/` | 测试用微型栅格、样本和边界的构造代码。 |
| `integration/` | 跨模块读写和流程衔接。 |
| `optimized_classification/` | 22 维输入、对象分割、集成分类、后处理和评价。 |
| `acceptance/` | 输入登记、数据证据、面积平衡等阶段验收。 |
| `qgis/` | 工程配置、图层与布局相关约定。 |

合成输入用于验证算法和接口。需要本机真实影像、样本或 QGIS 工程的检查，按 [验收矩阵](../docs/04-acceptance.md) 单独记录证据。测试通过不等于取得外部独立精度。前端构建在 `web/` 下运行 `npm.cmd run build`。
