# 当前数据缺口与使用边界（2026-11-23）

本文件按 F:/工程实践3 本机实测更新。交付报告与源码中的历史入库记录不代表本机原始数据已就位。原缺口登记保存于 .cache/delivery-integration-20261118/before/reports/data/data_gaps.md；原始交付副本保持不变。

## 已接入及已恢复

| 数据或成果 | 当前本机状态 |
| --- | --- |
| 1992 年处理后反射率 | 1992-08-16，6 波段、30 m、EPSG:32648 |
| 2021 年处理后反射率 | 2021-07-31 夏季交付，6 波段、30 m；不是原方案 2 月影像 |
| 特征 | 基线 19 维保留；三个完整 22 维网格通过真实输入检查，原 18 项逐值保留，有效像元数量不变 |
| 标注 | 1992 年 45 面 / 2021 年 44 面；label_source=manual_annotation 为交付属性，未重新判读 |
| 样本交接 | 冻结分组已复用；训练表复现、holdout.csv 重建，两期 train/holdout 组和像元交集均为零 |
| 边界 | 研究区及 9 街镇几何有效，街镇拼合覆盖研究区；来源年份证明仍见 G5 |
| 网格 | 按实际栅格与边界生成 grid_30m.json、grid_15m.json、aoi_30m.tif |
| 分类与变化 | 已导入两期 final；变化逐像元重算一致，统计表复现，共同有效掩膜已恢复 |
| 精度复算 | 同一冻结样本下 final OA：1992=0.9246731097、2021=0.8675707350；属于内部一致性 |
| QGIS | 工程已重建，原生 QGIS 3.44 加载 .qgz/.qgs 均为 12/12 有效图层、4 个布局可读；未验收最终打印出图 |

## 缺口清单

| 编号 | 剩余问题 | 影响与具体输入 |
| --- | --- | --- |
| G1（L2 已处理） | 夏季 L1/PAN 仍待获取 | 两期选用 L2 与 2021 冬季候选景的六波段、QA 和 MTL 均已接入；两期 SR 及有效掩膜复现无差异。夏季 L1 B8 已在 USGS 目录定位，下载跳转到 EROS 登录。 |
| G2 | 模型与 raw 分类图缺失 | 缺 outputs/models/{year}/rf.joblib 和 outputs/rasters/lulc_{year}_raw_30m.tif；无法重放完整模型预测与 raw→Sieve→final 评价。本次未训练真实模型。 |
| G3（技术交接已处理） | 三个完整 22 维网格已生成并验证 | 已下载校验 Copernicus GLO-30/HydroRIVERS，完成 elevation_m/slope_deg/twi/river_distance_m；1992/30、2021/30、2021/15 的 features.tif、valid_features.tif、features.json 全部通过 load_inputs。公开源为共同静态参考，未核实为同期历史地形/河道；15 m 融合来源仍待 PAN 原件核验。 |
| G4 | 其余驱动资料与精细历史来源不足 | 公开 DEM/河网的来源、版本、参考时期、坐标系与区域几何已登记，四项计算完成；其历史同期适用性没有因此被证明。道路、地铁、保护地、规划分区等资料仍缺。若研究要求裸地 DTM、地方渠网或同年实测，需要另取适用来源。 |
| G5 | 边界的来源与年份证据不足 | 交付字段为 2021 年制，几何拼合验证通过；仍缺正式边界原件、来源说明及年份核对证据，不将 geometry valid 当作来源 verified。 |
| G6 | 1992 年一个样本面自相交 | sample_id=1992_c2_g08_p01、group_id=c2_g08，Self-intersection[426226.431288696 3404124.19453442]。保持原几何、原组；现有栅格提取可执行，不等于几何验收通过。 |
| G7 | 缺独立外部判读集与面积核验 | 纯度过滤使用分类输入指数约束原样本，城镇/水体 F1=1.0 不能证明图面泛化精度；还需独立样本、可核对年份的土地利用图或统计资料。1992 年耕地/林草分项不作可靠面积结论。 |
| G8（已处理） | F 盘独立环境已建立 | F:/工程实践3/.venv 使用独立 Python 3.11，禁用用户站点；GIS、ML、Numba 与原生 pydensecrf 均从项目环境导入，未读取 C 盘用户 Python 包。pip check、DenseCRF 原生推断及 PROJ 转换验证通过。安装用 requirements.txt、requirements-lock.txt 和 conda-win-64.lock.txt；joblib 临时目录设在 F 盘 ASCII 路径。 |
| G9（本地接入已完成） | Vue 静态成果页已接通 | 本地发布清单和 11 项从 xindu-manual-20261123 批次导出的资源可读取。地图、精度、转移、地形水文、景观、驱动、政策时间轴和下载已验证。政策功能区与正式基本农田空间叠加仍待边界资料。 |
| G10 | 最终地图出图未验收 | 交付包含 PNG，QGIS 图层和布局可加载；本次没有将其当作版式、图例、比例尺、标注和 300 dpi 导出完整验收。 |
| G11（训练样本已接入） | 已为新算法准备实景实验样本 | 分离原始基线交付与实验副本。原 45/44 面文件、基线 25% 冻结分组保持；独立实验使用跨年空间连通分组，自相交 ROI 排除，同年异类交叠区域从实验副本排除。独立外部样本仍缺。 |

## 路径与特征约定

- 当前工作根目录由 .env 指向本项目 data/outputs/reports；scratch 也在 F 盘。
- 基线使用 xindu_baseline_f19_v1：6 反射波段 + 7 指数 + 6 局部统计。25% 分组留出沿用交付。
- xindu_f22_v1 的 22 项真实特征交接已完成：前 18 项加公开静态 DEM/河网计算的后四项；原 xindu_f18_spectral_texture_v1 和 19 维基线保留。优化版已建立独立的空间留出划分，训练留出约 70/30，按每期每类的有效空间组计。
- 2021 年 15 m 六波段融合影像和展示分类不能替代优化版 15 m 的 22 维科学交接，更不补造 1992 年 15 m 数据。
- 06_bcd.py --step check 的 ready 仅表示基本文件和所选依赖已就位，没有执行训练、完整空间分析或 GeoDetector，也没有证明因子来源齐全。

## 证据

- reports/data/2026-11-18-delivery-input-checks.json：真实输入、分组、样本与几何问题。
- reports/data/2026-11-18-delivery-product-checks.json：变化、面积、最终图 OA 复算。
- reports/data/2026-11-18-feature-readiness.json：基线/优化版差异、三个网格阻塞、依赖位置。
- reports/data/2026-11-18-qgis-build.json、2026-11-18-qgis-check.json、2026-11-18-qgis-native.json：工程生成、检查和真加载。
- .cache/delivery-integration-20261118/pytest.log、pytest-results.xml：本次全量测试实际结果。

后续已安装独立项目环境并补算现有影像可计算的 18 项特征，未下载业务原件、未重训真实模型、未重新划分验证样本、未自动修复几何。缺失、未执行与不合格项目分别保留，不通过改写测试预期值或伪造输入将它们标记为通过。

后续证据：reports/data/2026-11-18-project-environment.json、2026-11-18-partial-features.json、2026-11-18-partial-feature-validation.json；待补原件清单：docs/15-required-original-data.md。

独立环境最新全量检查：180 项，176 通过、3 项原始 L2 验收失败、1 项实景 L2 缺失跳过；优化版 47 项均通过。结果见 reports/data/2026-11-18-optimized-environment-checks.json，最新日志见 .cache/optimized-features-environment/pytest.log。

2026-11-19：公开原件 3 项整文件校验及河网 ZIP CRC 通过，入选 699 条河段均有效；三个 22 维真实网格检查通过。全量 183 项：179 通过、3 项原始 L2 验收失败、1 项实景窗口跳过，优化版 50 项全部通过。最新证据见 reports/data/2026-11-19-complete-feature-checks.json 和 .cache/terrain-hydro-20261119/pytest.log；来源说明见 docs/16-terrain-hydro-sources.md。

2026-11-23 实测全量项目测试 184 项全部通过，其中优化版 51 项。数据校验见 reports/data/2026-11-23-landsat-ingest.json、2026-11-23-clcd-ingest.json。1992 年 CLCD 已接入为辅助资料，尚无适用的相对辐射归一化验证，因此本轮人工样本分类未启用 CVA。
