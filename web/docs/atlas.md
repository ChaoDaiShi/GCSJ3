# 新都区建设用地变化图志

首页默认选择 ExtraTrees 和对象随机森林。A 控制首页、街镇、地类转移、景观及精度复核，B 用于对照。面积是分类图统计，未作独立样本误差校正。下文的 89.47 km² 和五张组图保留原交付口径。卫星影像和 NDVI 曲面来自观测，不随模型改变。

用 [方法矩阵](http://127.0.0.1:8765/#experiments) 对比 11 种方案。在 [空间专题](http://127.0.0.1:8765/#analysis) 切换模型后，点右上角目录进入完整分析工作台，仍使用相同的 A、B。15 米只有 2021 年，单独用于对照。

## 启动已有成果

Windows 用户在仓库根目录执行 `./启动图志.ps1`，可在后台启动图志或复用已启动的服务。可用 `-PythonPrefix` 指定 Python 环境目录。输入资料及前端依赖齐全时，`./启动图志.ps1 -Rebuild` 会重新发布数据并构建前端。以下是手动启动方式。

在仓库根目录打开 PowerShell，激活项目 Python 3.11 地理计算环境。若 `outputs/atlas/` 已有 `unified/api/v1/manifest.json`、对应批次文件、`unified/database/` 和 `site/`，直接运行即可。

```powershell
python -B src/serve_web.py
```

打开[图志首页](http://127.0.0.1:8765/)。服务只监听本机，保留运行窗口，按 Ctrl+C 停止。已有服务可直接访问。只修改前端时执行下文的 `build:atlas`，沿用同一数据批次。

## 答辩演示顺序

1. **先看同一地点。** 桌面滚动时，GSAP ScrollTrigger 将封面影像过渡到[卫星对照](http://127.0.0.1:8765/#geography)。拖动分隔线，切换植被指数（NDVI）、自然色和短波红外。点图或用方向键逐像元取样，查看两期六波段光谱。手机可直接滑动页面，系统开启减少动态效果时仍能操作图表。
2. **从像元追到片区。** 在[光谱](http://127.0.0.1:8765/#probe)下选「把这个位置放到三维曲面上」。[空间曲面](http://127.0.0.1:8765/#surface)可切换 450、600、900 m 格网。默认高度为 1992 年平均 NDVI 减 2021 年平均 NDVI，正值表示下降。选「查格心光谱」可返回对应的中心像元，单像元读数与格网均值应分开解释。
3. **拆开净增量。** [用地变化](http://127.0.0.1:8765/#change)的面积交集表示两期持续建设用地，另外两部分表示转出和转入。用土地流向和转移矩阵核对，再到[街镇对比](http://127.0.0.1:8765/#towns)切换净增量与年均强度。环形矩阵比较所选街镇的五项名次，三元图展示新增、持续、转出占三者总和的比例。勾选街镇后，后端重新汇总。
4. **检查分类依据和误差。** [联合频数曲面](http://127.0.0.1:8765/#distribution)横、纵轴分别为同址像元两期 NDVI，峰高为该组合出现的次数。[方法矩阵](http://127.0.0.1:8765/#experiments)对角线给出总体精度（OA），其他格为列方法减行方法，单位为百分点。点交叉格比较两种方法。到[精度复核](http://127.0.0.1:8765/#accuracy)选择算法及参考类别，保留全部预测列，查看错分流向。
5. **带走结果。** 两张曲面均可拖动旋转、点选、俯视、放大，用滑块移动剖面，立体视角下可剖切。按 Esc 退出放大。格网、街镇和混淆矩阵可分别导出 CSV。[数据与成果](http://127.0.0.1:8765/#sources)提供两期影像与分布、空间曲面、联合频数曲面、街镇变化、方法与混淆五张组图，可按需下载 PDF、SVG、PNG，以及统计 CSV、来源 JSON。

## 如何核对数字

| 范围 | 核对结果 | 解释限制 |
| --- | --- | --- |
| 2021 年区界及九个街镇 | 全区 497.031646 km²，共同有效 481.342017 km²，占 96.84%。持续 12.932928、转入 97.483955、转出 8.009542 km² | 原报告净增 89.474414 km²。各项独立舍入，复核请使用 CSV 原精度。未用旧县界重算或分摊 |
| 年均扩张强度 | 净增面积 ÷ 辖区面积 ÷ 29 年，以 %/年表示。大丰街道净增排第六，年均强度排第一 | 多街镇按辖区面积加权。大丰街道共同有效覆盖率为 76.33%，解读排名时应一并注明 |
| 两景矩形窗口 | 1,356 × 1,070 像元，30 m，EPSG:32648。两期 NDVI 共同有效 1,383,725 对 | 包含邻区。曲面高度表达指数或频数，不能当作地形，也不能直接据此认定建设用地 |
| 空间曲面 | 600 m 对应 20 × 20 像元。3,347 个格网达到阈值，计入 1,329,671 对 | 从窗口中心对齐整格，边缘余量舍去。两期共同有效率至少 70% 才绘制，缺测留空。降幅用舍入前的均值计算 |
| 联合频数曲面 | 1992 轴为 0 至 0.8，2021 轴为 −0.1 至 0.9。区间内 1,383,093 对，区间外 632 对。默认组距 0.02，峰值 14,411 对 | 可切换 0.01、0.025。空分箱计零。科研图 1d 的两轴均为 −0.3 至 0.9，组距 0.01 |
| [历史区位参考](http://127.0.0.1:8765/#reference) | 四个参考包共 19 个文件。2008 年版四川地名在参考窗口有 859 个点，落入 390 个非空的 2 km 方格 | 资料标称 1990 年的县界年份字段为 0，另一份县界年份待核。2023 年成都市界来自锐多宝、CTAMap，仅供非商业教学参考。地名点密度仅描述记录分布 |

[四分类实验](../../docs/17-classification-comparison.md)按同年、同网格和同批留出样本比较。按表内精度计算，30 m 的 Stacking 加入 DenseCRF 后，1992 年 OA 变化 −0.99 个百分点，2021 年变化 +17.41 个百分点。同一可比范围内，对象集成加 DenseCRF 估得净增 109.626312 km²，比原交付高 20.151898 km²。差异体现分类方法的影响。

原交付随机森林的两期 OA 为 92.47% 和 86.76%，反映另一批样本的内部一致性，不能直接与上述实验相减。[不透水面实验](../../docs/18-impervious-label-first.md)按各方案可判点计算弱标签误报占比，另列两期可判面积比例，独立外部验证仍待完成。

## 从原资料重新发布

以下命令按仓库默认相对路径编写，适用于已激活的 Python 环境和 PowerShell。已完成的导入、缓存步骤可跳过。

### 1. 核对环境与输入

- Python 依赖见 [environment.yml](../../environment.yml) 和 [requirements-lock.txt](../../requirements-lock.txt)。检查 GDAL、Rasterio、GeoPandas、NumPy、Matplotlib、Requests 可用，GDAL 支持 WebP。制图使用项目 Python 环境的 Matplotlib，需有可用中文字体。
- 使用 [configs/project.toml](../../configs/project.toml) 及根目录 `.env`。首次配置可复制 [.env.example](../../.env.example)。`RS_DATA_ROOT` 和 `RS_REPORT_ROOT` 默认指向 `data` 和 `reports`，进程环境变量优先。导入脚本单独使用 `--data`，发布脚本单独使用 `--out`，切换路径后须同步调整服务参数。
- 核对 `reports/analysis/statistics.json` 及 1992、2021 各自的 `reports/data/preprocess_<年>.json`、`reports/accuracy/training_<年>.json` 和 `reports/accuracy/evaluation_<年>.json`。分类方法与不透水面对照还读取前述两份实验文档中的表格。
- 前端使用 Node.js 和 npm，按 [web/package-lock.json](../package-lock.json) 安装依赖。测试用 Playwright Core 调用本机 Chrome 或 Edge，可用 `PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH` 指定浏览器可执行文件。

### 2. 导入区位资料，缓存卫星窗口

将 QQ 下载的四个原包放在同一目录。脚本按 `1990年县级区划矢量数据.zip`、`县级_截止08年_shp.rar`、`成都市_510100_*.zip` 和 `全国政区图-村级-point.zip` 匹配，每项各一份。示例假定 UnRAR.exe 已加入 PATH。

```powershell
python -B tools/web/import_reference.py "../原始资料/QQ下载" --data data --unrar UnRAR.exe
python -B tools/web/atlas_landsat.py --fetch
```

导入仅提取所需文件至 `data/raw/`，在 `data/catalog/atlas_sources.csv` 登记原包和文件的 SHA-256。发布时会再次核验已提取文件。

`--fetch` 通过 Microsoft Planetary Computer 公共目录读取 [USGS Landsat Collection 2 Level-2](https://www.usgs.gov/landsat-missions/landsat-collection-2-level-2-science-products) 的两景窗口。脚本核对报告产品号与日期，将六个反射率波段、QA_PIXEL、QA_RADSAT、MTL 和 `sources.json` 缓存在 `data/interim/atlas/<产品号>/`。完整缓存可离线重绘，省略 `--fetch` 运行同一脚本可检查两景数据。

| 日期 | 产品号 |
| --- | --- |
| 1992-08-16 | `LT05_L2SP_129039_19920816_20200914_02_T1` |
| 2021-07-31 | `LC08_L2SP_129039_20210731_20210804_02_T1` |

六波段反射率按 DN × 0.0000275 − 0.2 还原，使用[质量波段](https://www.usgs.gov/landsat-missions/landsat-collection-2-quality-assessment-bands)掩膜。连续值用双线性插值、掩膜用最近邻配准。NDVI 为（近红外 − 红光）÷（近红外 + 红光），分母须为正。曲面与取样使用配准后的数值。网页展示图和[可选封面背景](atlas-art.md)均不参与统计。

### 3. 发布数据、构建网站

```powershell
$env:MPLBACKEND = 'Agg'
python -B tools/web/export_web_results.py --standalone-run outputs/standalone_classification/xindu-objects-v5 --impervious-run outputs/impervious/xindu-single-models-v4
python -B tools/web/publish_atlas.py
python -B tools/web/integrate_atlas.py
npm.cmd --prefix web ci
npm.cmd --prefix web run build:atlas
```

首次安装或锁文件变化时运行 `ci`。发布脚本调用 [atlas_surfaces.py](../../tools/web/atlas_surfaces.py) 生成六档格网，调用 [atlas_figures.py](../../tools/web/atlas_figures.py) 重绘五组科研图。数据和后台快照写入完毕后，清单切换至新批次。构建完成后按文首命令启动服务。

| 位置 | 内容 |
| --- | --- |
| `outputs/atlas/site/` | Vue 前端构建结果 |
| `outputs/atlas/api/v1/manifest.json` | 原图志批次号、发布时间及资源路径 |
| `outputs/atlas/api/v1/runs/<run_id>/` | `atlas.json`、`expansion.json`、`method_comparison.json`，以及 `figures/` 下的影像、格网与组图 |
| `outputs/atlas/database/` | 同批次 `.sqlite` 分析快照和 `.npy` 光谱数组，仅由后端读取 |

统一发布位于 `outputs/atlas/unified/`，其中 `api/v1/manifest.json` 是唯一服务清单，`database/` 保存该批次的 11 模型统计快照和光谱数组。当前机器的图志原料已按校验结果放在 `outputs/atlas/inputs/`，启动脚本的 `-Rebuild` 会复用它和已导出的模型数据。

### 4. 检验交互与接口

保持 8765 服务运行，在另一终端执行测试。需要热更新时另开终端执行 `npm.cmd --prefix web run dev:atlas`，访问[开发预览](http://127.0.0.1:5173/)。开发服务器将 `/api/v1/` 转发到 8765。

```powershell
python -B -m pytest -q tests/unit/test_atlas.py
npm.cmd --prefix web run test:atlas -- --screens
```

Python 测试用独立样例核对格网、分箱和取样。网页测试默认连接 8765 的实测批次，可用 `ATLAS_BASE` 指向开发预览。带 `--screens` 时，截图写入 `outputs/atlas/qa/`。

需要展示截图时，运行 `npm.cmd --prefix web run test:atlas -- --gallery`。脚本在独立的无头浏览器中按章节取景，将 7 张宽 2000 像素的 PNG 保存到 `outputs/atlas/qa/gallery/`。

前端先请求 `GET /api/v1/manifest.json`，再向 `/api/v1/analysis/` 下的接口发送含 `run_id` 的 JSON。切换批次后旧请求会返回 409，刷新页面即可读取新批次。

| POST 接口 | 附加参数 | 返回的分析内容 |
| --- | --- | --- |
| `probe` | 整数 `column`、`row`，从左上角 0 开始 | 同址两期原尺度六波段反射率与 NDVI，缺测期为 `null` |
| `expansion` | 指标 `metric`、街镇编码字符串数组 `units` | 选中街镇的明细和汇总 |
| `accuracy` | 参考类别整数数组 `classes`，全选时传 `null` | 两期混淆矩阵及按所选参考行复算的指标 |
