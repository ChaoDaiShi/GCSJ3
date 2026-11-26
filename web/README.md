# 新都遥感前端

Vue 3 + TypeScript + Vite 的独立前端应用，读取后端 API 契约 v1。页面按路由拆分，发布清单集中存放在 Pinia store，HTTP 访问集中在 `src/services/api.ts`。

## 启动

```powershell
npm install
npm run dev
```

默认访问 `http://localhost:5173`。默认 API 地址为同源 `/api/v1/`；可在页面左侧「接口设置」中改为后端地址。跨域部署时，后端需允许当前前端源访问。

## 载入本机实景成果

在仓库根目录运行：

```powershell
. .\activate-rs-city.ps1
python tools/export_web_results.py
```

此命令以本机 `xindu-manual-20261123` 批次为源，生成 `web/public/api/v1/` 中的静态成果。文件随本地构建供页面读取并留在 Git 之外。地图切换 1992、2021 或变化图，也可单独开关研究区、九街镇和河网。成果中心提供图件、统计、TIFF 与报告的本地下载。

15 m 评价单独展示。地类转移按行政边界精确裁切，暴露和景观专题按 30 m 像元中心统计。暴露分析以 200/500 m 河距和研究区 TWI 第 80 百分位筛查。驱动因素采用可比覆盖不低于 80% 的 500 m 格网，展示现有四个因子的空间关联。政策页提供来源时间轴，功能区叠加等待带年份和来源的空间边界。

2026-11-25 复核新增 18/22 维分类消融、地块等权 OA、CRF 前后区级面积对照，以及驱动分层敏感性和分层均值。需要重算消融时，先运行 `python tools/audit_web_batch.py`，再运行成果导出脚本。成果中心从 `reports/2026-11-25-xindu-classification-analysis.pdf` 获取方法报告。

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
