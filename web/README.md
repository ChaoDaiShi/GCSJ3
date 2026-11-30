# 新都遥感分析工作台

Vue 3、ECharts 和 GSAP 负责图表与交互。Python 服务从当前发布批次的 SQLite 快照读取数据，计算街镇汇总与 GeoDetector 结果。离线分类和空间分析继续使用原有脚本。

## 本地查看

在仓库根目录启动已配置的 `rs-city` 遥感环境。已有 `web/public/api/v1/manifest.json` 时可直接使用该批次。首次运行且本机有历史报告时，可以发布单方案历史批次。

```powershell
python -B src/06_bcd.py --step publish-archive
npm --prefix web install
npm --prefix web run build
python -B src/serve_web.py
```

访问 [http://127.0.0.1:8765](http://127.0.0.1:8765)。历史批次从 `reports/accuracy/evaluation_*.json` 和 `reports/analysis/statistics.json` 导入精度与九街镇扩张。该批次的精度属于同源规则下的内部一致性评价。地图对照和卫星遥感的驱动因素依赖各自的源数据和发布结果。

开发时保持 Python 服务运行，在另一个终端执行 `npm --prefix web run dev`，通过 Vite 地址访问页面。Vite 将 `/api/v1/analysis/` 转发给本机 8765 端口，发布文件直接从 `web/public` 读取。

## 发布双方案与因子数据

准备两期特征、训练与留出样本以及统一行政边界。地形和交通等因子按 `configs/bcd.toml` 登记。若分类成果已核验，可直接运行分析和发布步骤。

```powershell
python -B src/06_bcd.py --step classify --methods rf svm
python -B src/06_bcd.py --step analyze --source rf
python -B src/06_bcd.py --step analyze --source svm
python -B src/06_bcd.py --step publish --compare rf svm
```

发布批次包含 `web/public/api/v1/` 下的清单、JSON 和 PNG，以及 `.cache/web-analysis/` 下的 SQLite 快照。两套方案的原始因子网格及离散化参数从本次分析结果导入。旧版分析成果可重新执行 `--step analyze` 生成带哈希的可重算因子网格。合成数据联调使用 `--data-origin mock`。

## 分析接口

| 请求 | 参数 | 返回 |
| --- | --- | --- |
| `GET /api/v1/analysis/options` | 查询参数 `run_id` | 方案、可勾选因子、街镇 |
| `POST /api/v1/analysis/expansion` | JSON `run_id`、`metric`、`units` | 各方案的街镇数值和所选范围汇总。年均扩张强度按辖区面积加权 |
| `POST /api/v1/analysis/drivers` | JSON `run_id`、`method`、`factors`、`scatter_factor` | 样本数、解释力、显著性、双因子交互和散点坐标 |
| `POST /api/v1/analysis/associations` | JSON `run_id`、`method`、`metric`、`units`、`factors` | 街镇共同样本数、Pearson 与 Spearman 系数、散点和观测区间内的拟合线 |
| `POST /api/v1/analysis/accuracy` | JSON `run_id`、`classes`（真值类别编码数组，全部为 `null`） | 按方案及年份返回像元数、总体精度、Kappa、混淆矩阵及分地类精度 |

响应使用 `{ run_id, data }`。切换因子后，后端取所选因子均有效的共同网格，重新离散化并运行原有 GeoDetector，使用发布批次记录的分箱、置换次数与随机种子。同一页面会显示本次计算的网格数。

街镇关联使用当前批次的街镇统计和所勾选特征的共同完整样本。可用特征由 `options.methods[].association_factors` 返回。拟合线与相关系数要求至少三个有效街镇和非恒定指标。分类精度页用混淆矩阵、雷达图、环形图、错误流向和两期差值展示留出结果；街镇页的排名、散点与增减图共用筛选结果。

在线精度复核从 SQLite 中读取所选真值行，保留所有预测列，包括未分类像元。选中部分真值类别时，UA、PA 和总体精度等指标对应筛选后的样本。早期批次可重新发布以启用此接口。

成果字段和跨方案差值条件见 [方法对比成果契约](docs/method-comparison.md)。前端依赖包含本地的 Apache ECharts 5.6.0 和 GSAP 3.13.0，版本及许可声明随上游源文件提供。
