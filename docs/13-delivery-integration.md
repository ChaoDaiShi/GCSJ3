# 2026-11-18 补充交付接入说明

**同日后续进展：** 已在 F 盘项目 `.venv` 建立独立环境，安装原生 DenseCRF，补算三个网格的 18 维部分特征；剩余地形/水文四项待真实来源。下面记录首次接入阶段的验证过程；最新环境和安装见 [环境说明](14-project-environment.md)，原始数据需求见 [清单](15-required-original-data.md)。

## 数据入口与工作副本

本次接入用户提供的 `GCSJ3_delivery_2026-11-10.zip`。两个补充包各有 153 个文件，清单登记的 152 项均通过大小和 SHA-256 校验。两包数据/成果二进制文件一致，2021 年分组 JSON 语义相同；无编号包的报告包含更完整的四类变化与局限说明，因此作为本次来源。

原始解压件保存在 `F:/rs-data/xindu/deliveries/2026-11-18/delivery-original`，当前项目使用文件副本。实际导入清单及被替换的本地文件保存于 `.cache/delivery-integration-20261118/`。不将交付包的 README、配置或命令当作操作授权；按当前代码和实际数据核验后执行。

`.env` 的工作目录为 `RS_DATA_ROOT=./data`、`RS_OUTPUT_ROOT=./outputs`、`RS_REPORT_ROOT=./reports`、`RS_SCRATCH_ROOT=./.cache/processing`，均相对于项目根目录。本机 `.env` 和业务数据保持 Git 忽略。

| 交付位置 | 当前项目读取位置 | 处理 |
| --- | --- | --- |
| `data/processed/{year}/sr_30m.tif`、`valid_sr_30m.tif` | 同路径 | 复制原件，不重算反射率 |
| `data/processed/features/feat_{year}_30m.tif` | 保留交付位置，并复制到 `data/processed/{year}/features_30m.tif` | 内容与波段顺序相同 |
| `data/samples/{year}/labels.gpkg` | 同路径 | 原始样本面保留，不修改几何或分组 |
| `data/samples/{year}/train.csv`、`split.json` | `data/processed/samples/{year}/` | 复制交付分组作为冻结输入 |
| 未提供 `holdout.csv` | `data/processed/samples/{year}/holdout.csv` | 运行现有 `build_samples` 提取，不重新划分 |
| `data/processed/boundaries/xindu_2021.gpkg` | 同路径 | study_area 及 9 个 townships |
| 未提供网格 JSON/AOI | `data/processed/grids/` | 按实际栅格 CRS、仿射变换、宽高及边界生成；AOI 使用 all_touched |
| `outputs/rasters/`、`vectors/`、`tables/`、`maps/` | 同路径 | 工作副本；变化分析复算后核对交付成果 |
| 未提供共同有效掩膜 | `data/processed/common/valid_common_30m.tif` | 现有 `analyze_change` 由两期有效分类及 AOI 重建 |

## 特征和样本口径

当前 `configs/project.toml` 标识 `xindu_baseline_f19_v1`。两期均为 30 m、EPSG:32648、四类，特征顺序必须同时等于配置 `features.order`、`feature_stack.order` 和 TIFF band descriptions：

```text
blue, green, red, nir, swir1, swir2,
ndvi, savi, mndwi, ndbi, ui, bsi, ibi,
nir_mean, nir_std, red_mean, red_std, swir1_mean, swir1_std
```

基线分组留出比例沿用交付的 25%。1992 年 45 组、训练 5,932 像元/留出 3,518 像元；2021 年 44 组、训练 18,365 像元/留出 5,973 像元。重提取后交付训练表可复现，group 映射未变，训练与留出的组交集及像元交集均为零。

优化版继续使用 `configs/optimized_classification.toml` 和 `xindu_f22_v1`，样本方案为另一套 30% 组留出；本次不切换或重做交付划分。优化版 22 维不是基线 19 维追加三个波段：

| 与 19 维交付比较 | 特征 |
| --- | --- |
| 优化版另外需要的 7 项 | `glcm_contrast`、`glcm_variance`、`glcm_entropy`、`elevation_m`、`slope_deg`、`twi`、`river_distance_m` |
| 基线额外使用、优化版不采用的 4 项 | `red_mean`、`red_std`、`swir1_mean`、`swir1_std` |
| 两套共同的 15 项 | 6 个反射波段、7 个光谱指数、`nir_mean`、`nir_std` |

不得将现有 19 维 TIFF 复制到优化版目录并标记为 22 维。优化版实际读取 `data/processed/optimized_classification/{year}/{resolution}m/{features.tif,valid_features.tif,features.json}` 与其 `grids/grid_{resolution}m.json`。2021 年 15 m 展示分类和六波段融合影像不满足该交接要求。

配置 `imagery.requested_date_*` 保留原方案日期，`observed_date_*` 记录交付元数据中的 1992-08-16 与 2021-07-31。2021 年 2 月仍可作为原始方案记录，不能写成此次处理后栅格的拍摄日期。实际 19 维交付不代表 DEM、原始卫星波段或 QA 已入库。

## 本次检查与使用边界

- 有效掩膜内的 19 个特征全部有限，且不等于 NoData；两期栅格与掩膜网格一致。
- 依据恢复的冻结留出像元复算 final OA：1992 年 `0.9246731097214327`，2021 年 `0.8675707349740499`，与交付记录相同。这仍是同一纯度过滤和样本规则下的内部一致性，不新增独立精度证据。
- 变化栅格重算像元差异为 0；九街镇及区级面积表可复现。共同有效范围 481.342017 km²，建设用地净增 89.474414 km²。面积最终与行政面求交，不能直接以触边像元数乘 900 m²代替。
- 1992 年样本 `1992_c2_g08_p01` 存在自相交，未自动修复、未剔除。原几何可被现有栅格化提取流程读取，并不表示几何验收合格。
- 两期模型、raw 分类图、原始 L2/QA/MTL 未提供，不能复现完整预处理、模型预测与 raw→final 评价。没有为测试填造原件或复制 final 冒充 raw。
- 独立判读验证集、外部土地利用/面积核验资料、正式边界来源与年份证明仍需补充。

本次实测证据位于 `reports/data/2026-11-18-*.json`，测试日志和 XML 位于 `.cache/delivery-integration-20261118/`。详细缺口见 [当前缺口登记](../reports/data/data_gaps.md)。

## 首次接入检查结果（2026-11-18，独立环境建立前）

| 检查 | 实测结果 |
| --- | --- |
| 全量 pytest，含本地优化版 | 175 项：170 通过、3 失败、2 跳过，耗时 179.52 秒 |
| 本地优化版合成微型测试 | 42 项均通过；不代表三个真实优化版网格就绪 |
| 剩余失败 | `test_v1_d01_scene_catalog_and_mtl`、`test_v1_d02_reflective_bands_qa_and_mtl_readable`、`test_v1_d03_acquisition_date_and_cloud_cover`，均涉及缺失的真实 L2 原件/登记；没有改写为通过 |
| 跳过 | 实景 1992 L2 窗口缺原件；DenseCRF 可选测试缺 pydensecrf |
| QGIS 工程检查 | 构建 PASSED，17 项检查通过，0 失败、0 警告 |
| 原生 QGIS 3.44.15 | `.qgz` 和 `.qgs` 均为 12/12 图层有效、4 个布局可读；未执行最终制图版式验收 |
| BCD 基本入口检查 | 6 个分类任务和基线空间分析入口的基本文件 ready；只执行 check，未训练/运行完整高级分析，驱动因子仍缺 |
| 优化版真实输入检查 | 1992/30 m、2021/30 m、2021/15 m 全部 blocked：缺独立 22 维交接 |

本次还将实景窗口测试写错的 `129/044` 改为正确的 `129/039`，其余原件验收断言保留。F 盘解释器当前会读取 C 盘已有的 Python 用户目录包；依赖来源已记录，未安装依赖或更改 C 盘。

## 可重复检查

在项目根目录点号加载 `activate-rs-city.ps1` 后使用现有命令：

```powershell
python -B -m pytest -q -ra -p no:cacheprovider --basetemp F:/rs-tools/tmp/xindu-delivery-recheck
python -B src/06_bcd.py --config configs/project.toml --env-file .env --step check
```

`06_bcd.py --step check` 会写就绪清单，不启动训练。缺少可选包、因子或优化版真实输入时应如实保留阻塞记录；单元测试中的合成微型模型通过不等于真实优化版完成。
