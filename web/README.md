# 新都遥感前端

在「成果中心」或侧栏打开「不透水面分类」即可进入 `/impervious`。运行 `python -B tools/web/publish_impervious.py outputs/impervious/xindu-20261210-v2` 将该实验的地图和统计接入本机已有发布批次。页面可切换年份与拒判口径，冻结判读点留在 QGIS 工程中。详见[分类实验说明](../docs/18-impervious-label-first.md)。

Vue 3 + TypeScript + Vite 的独立前端应用，默认读取本机导出的静态成果，数据格式遵循 API v1 契约。页面按路由拆分，发布清单集中存放在 Pinia store，HTTP 访问集中在 `src/services/api.ts`。

## 启动

在 `web/` 下执行：

```powershell
$env:npm_config_cache = 'F:\rs-tools\cache\npm'
npm.cmd ci
npm.cmd run dev
```

默认访问 `http://localhost:5173`。默认 API 地址为同源 `/api/v1/`；可在页面左侧「接口设置」中改为后端地址。跨域部署时，后端需允许当前前端源访问。

## 载入本机实景成果

在仓库根目录运行：

```powershell
. .\activate-rs-city.ps1
python -B tools/web/export_web_results.py
```

仅验证导出或另存成果时，可用 `--out` 指定其他目录。此命令以本机 `xindu-manual-20261123` 批次为源，生成 `web/public/api/v1/` 中的静态成果。文件随本地构建供页面读取并留在 Git 之外。地图切换 1992、2021 或变化图，也可单独开关研究区、九街镇和河网。成果中心提供图件、统计、TIFF 与报告的本地下载。

15 m 评价单独展示。地类转移按行政边界精确裁切，暴露和景观专题按 30 m 像元中心统计。暴露分析以 200/500 m 河距和研究区 TWI 第 80 百分位筛查。驱动因素采用可比覆盖不低于 80% 的 500 m 格网，展示现有四个因子的空间关联。政策页提供来源时间轴，功能区叠加等待带年份和来源的空间边界。

2026-11-25 复核新增 18/22 维分类消融、地块等权 OA、CRF 前后区级面积对照，以及驱动分层敏感性和分层均值。需要重新训练消融对照并更新本机批次时，先运行 `python -B tools/web/audit_web_batch.py`，再运行成果导出脚本。成果中心从 `reports/2026-11-25-xindu-classification-analysis.pdf` 获取方法报告。

## 目录

- `src/views/`：项目总览、地图、分析和成果页面。
- `src/components/`：可复用界面组件。
- `src/services/`：请求封装；路径使用 manifest 提供的 API 相对路径。
- `src/stores/`：跨页面共享状态，目前包含发布批次与连接状态。
- `src/types/`：接口字段类型。
- `src/router.ts`：页面路由与导航元数据。

## 扩展页面

1. 在 `src/router.ts` 新增路由，尽量为独立业务页面创建单独的 view。
2. 在 `src/App.vue` 的 `navigation` 增加导航项，并指定所属分组与图标。
3. 数据页面从 `release.manifest.resources` 获取资源状态及 `path`，只请求 `status: ready` 的资源；使用 `getResource<T>()` 读取 `{ run_id, data }` 包装中的 `data`。
4. 页面筛选留在浏览器内存中完成。不要将尚未发布的数据标成零，也不要将 `mock` 批次显示为真实研究结论。

清单 `release_state` 为 `not_published` 时保留空状态；`ready` 文件返回 404 时显示成果文件缺失，与未发布状态分开处理。

## 两种分析方式对比

访问 `/comparison` 并排查看同一批次的两套分类方案、精度、街镇扩张、分类图和驱动因素。在仓库根目录使用遥感计算环境，准备两期特征、训练与留出样本和统一边界后执行以下命令。若这些成果已是当前版本，可以直接发布。

```powershell
python -B src/06_bcd.py --step classify --methods rf svm
python -B src/06_bcd.py --step analyze --source rf
python -B src/06_bcd.py --step analyze --source svm
python -B src/06_bcd.py --step publish --compare rf svm
```

发布生成 `web/public/api/v1/manifest.json` 和同批次的 JSON、PNG。Vite 从默认同源路径读取，生产环境执行 `npm run build` 时会复制发布文件。`--compare` 左侧为方案 A，右侧为方案 B。可用 `--web-output` 指定独立静态站点的 API 目录。合成数据联调需要加 `--data-origin mock`，页面会标明数据用途。发布文件不纳入 Git。

发布字段、评价口径和图像路径见 [方法对比成果契约](docs/method-comparison.md)。

## 交互分析工作台


在仓库根目录启动已配置的 `rs-city` 遥感环境。已有 `web/public/api/v1/manifest.json` 时可直接使用该批次。如需使用在线复核，必须先发布带 SQLite 快照的批次。下方构建和启动命令不改写已有发布。

```powershell
npm.cmd --prefix web install
npm.cmd --prefix web run build
python -B src/serve_web.py
```

访问 [分析工作台](http://127.0.0.1:8765/workbench)。需要单方案历史批次时，另行运行 `python -B src/06_bcd.py --step publish-archive`，该命令会切换当前发布。历史批次从 `reports/accuracy/evaluation_*.json` 和 `reports/analysis/statistics.json` 导入精度与九街镇扩张。该批次的精度属于同源规则下的内部一致性评价。地图对照和卫星遥感的驱动因素依赖各自的源数据和发布结果。

开发时保持 Python 服务运行，在另一个终端执行 `npm.cmd --prefix web run dev`，通过 Vite 地址访问页面。Vite 将 `/api/v1/analysis/` 转发给本机 8765 端口，发布文件直接从 `web/public` 读取。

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
