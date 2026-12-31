# 新都遥感前端

## 统一入口

面向答辩的 Vue 图志用一条滚动路线展示同址影像、空间曲面、用地流向、街镇差异、联合频数曲面、方法对照和精度复核。参见[启动、数据来源与复现步骤](docs/atlas.md)。已有图志批次时，在仓库根目录运行 `./启动图志.ps1`，再打开[本机首页](http://127.0.0.1:8765/)。

## 图志与专题联动

图志 [算法矩阵](http://127.0.0.1:8765/#experiments) 可选择 A、B 两个模型。[空间专题](http://127.0.0.1:8765/#analysis) 提供分类与变化图、转移、驱动、地形水文、耕地景观及政策资料。右上角目录可进入完整工作台和所有分析页，刷新时保留地址中的模型选择。

- `/comparison` 展示四类土地覆盖。两期 30 米网格各有 11 种方案，2021 年 15 米网格有 9 种对象方案。默认对比极端随机树（ExtraTrees）与对象随机森林。两者使用同一网格的 22 维地块特征和同一批留出格子。点击「查看输入字段」可展开训练列。
- `/impervious` 展示不透水面。切换判定口径时地图和空间四折评价同步更新。出图口径有 8 个单独预测的模型和 1 个一致性方案，强制二分类提供 8 个模型。上方按共同可判点比较，下表按各自可判点统计。详见[分类实验说明](../docs/18-impervious-label-first.md)。
- `/comparison?scope=delivery` 支持任意两种方案对照。点「查看原交付双方案」可回到历史 19 维随机森林与集成模型的归档。两套历史成果使用不同测试集，精度分列展示。

Vue 3 + TypeScript + Vite 的独立前端应用，默认读取本机导出的静态成果，数据格式遵循 API v1 契约。页面按路由拆分，发布清单集中存放在 Pinia store，HTTP 访问集中在 `src/services/api.ts`。

## 跨页切换模型

工作台 `/workbench` 使用 A、B 两个选择框。选定的算法贯穿精度、街镇扩张、驱动因素和分类图。首页、时空地图、专题和成果中心使用主模型 A。交换 A、B 即可查看 B 对应的单模型专题。地址中的 `model` 和 `compare` 保存这两个选择。2021 年 15 米仅用于单年对照，跨年分析始终使用 30 米成果。

在成果中心选模型，可以下载两张原投影分类图、一张建设变化图、街镇扩张表、转移表以及包含驱动格网的专题 JSON。另列的历史资料保留原发布内容。政策事件共用同一套时间轴，正式功能区和基本农田边界仍缺，不能据此推算政策效应或基本农田占用面积。

## 从分类图查看地类转移

首页的模型选择同时控制地图、面积和街镇排名。点击 30 米分类图下方的转移链接，可进入该模型的两期分析。极端随机树的入口为 `/transitions?model=object_extra_trees`。选择街镇后，页面同时更新共同有效覆盖率、转移矩阵和各地类净转入。下载的 CSV 包含全区及九街镇，按 1992 年地类分行、2021 年地类分列，面积单位为平方千米。

只统计两期均有有效预测的区域。边界格子按交叠面积计入，保留面积从转入和转出中扣除。15 米只有 2021 年结果。以上面积来自分类图，未用独立变化样本校正。

## 启动

在项目根目录执行 `.\启动图志.ps1`，使用已发布批次，统一入口为 http://127.0.0.1:8765/ 。开发时可在 `web/` 下运行以下命令，前端通过代理访问同一服务。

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
python -B tools/web/export_web_results.py --standalone-run outputs/standalone_classification/xindu-objects-v5 --impervious-run outputs/impervious/xindu-single-models-v4
```

完成模型导出后，在已有图志原始批次的情况下运行 `python -B tools/web/integrate_atlas.py` 和 `npm.cmd --prefix web run build:atlas`，生成统一批次及网页。原图志和独立分析导出作为输入保留。完整的重新发布步骤见 [图志说明](docs/atlas.md)。

仅验证导出或另存成果时，可用 `--out` 指定其他目录。此命令以本机 `xindu-manual-20261123` 批次为源，生成 `web/public/api/v1/` 中的静态成果。文件随本地构建供页面读取并留在 Git 之外。地图可切换 1992、2021 或变化图。成果中心提供图件、统计、TIFF 与报告的本地下载。

如需重新训练到独立目录，第一条命令在各自的冻结对象训练表上拟合 MLP、KNN、逻辑回归和 ExtraTrees。第二条仅用于重跑不透水面二分类。导出时将对应的实验路径改成新目录。

```powershell
python -B tools/web/classifier_comparison.py --objects outputs/optimized_classification/xindu-manual-20261123 --out outputs/standalone_classification/repeat
python -B -m rs_urban.impervious run --batch data/processed/impervious/xindu-20261126-v1 --output outputs/impervious/repeat
```

导出命令会对每种模型分别重算。转移和扩张使用边界交面积，年均强度为净增面积除以辖区总面积和 29 年。地形、暴露和景观按 30 米像元中心统计，跨界斑块按街镇拆分。河距取 200 米、500 米，高湿度取共同有效范围内 TWI 第 80 百分位。建设用地重心按裁切后实际建设面积加权。

格网探测的因变量为新增建设面积占共同有效面积的比例，500 米格网要求可比覆盖率和各因子有效率均达到 80%。使用 5 级分位数分层、199 次置换，并对照 4 级与 6 级。街镇关联对四种扩张指标分别计算与辖区面积、期初建设面积、有效覆盖率的 Pearson 和 Spearman 相关。两种层级都只能说明关联。

2026-11-25 复核新增 18/22 维分类消融、地块等权 OA、CRF 前后区级面积对照，以及驱动分层敏感性和分层均值。需要重新训练消融对照并更新本机批次时，先运行 `python -B tools/web/audit_web_batch.py`，再运行成果导出脚本。成果中心从 `reports/2026-11-25-xindu-classification-analysis.pdf` 获取方法报告。

## 目录

- `src/views/`：项目总览、地图、分析和成果页面。
- `src/components/`：可复用界面组件。
- `src/services/`：请求封装；路径使用 manifest 提供的 API 相对路径。
- `src/stores/land.ts` 管理四分类模型选择和 `model_analysis.json` 专题数据。切换模型不依赖在线数据库。
- `src/types/`：接口字段类型。
- `src/router.ts`：页面路由与导航元数据。

## 扩展页面

1. 在 `src/router.ts` 新增路由，尽量为独立业务页面创建单独的 view。
2. 在 `src/App.vue` 的 `navigation` 增加导航项，并指定所属分组与图标。
3. 数据页面从 `release.manifest.resources` 获取资源状态及 `path`，只请求 `status: ready` 的资源；使用 `getResource<T>()` 读取 `{ run_id, data }` 包装中的 `data`。
4. 页面筛选留在浏览器内存中完成。不要将尚未发布的数据标成零，也不要将 `mock` 批次显示为真实研究结论。

清单 `release_state` 为 `not_published` 时保留空状态；`ready` 文件返回 404 时显示成果文件缺失，与未发布状态分开处理。

## 两种分析方式对比

访问 `/comparison?scope=delivery` 并排查看同一批次的两套分类方案、精度、街镇扩张、分类图和驱动因素。在仓库根目录使用遥感计算环境，准备两期特征、训练与留出样本和统一边界后执行以下命令。若这些成果已是当前版本，可以直接发布。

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
