# 2026-11-10　报告新增「与《团队执行方案》的差异说明」

## 触发

团队方案（`E:\工程实践3\成都市新都区遥感分类与多维城市扩张分析_团队执行方案.docx`）要求 22 维特征、OBIA-Stacking 分类、5 个多维分析维度。实际成果与方案存在多处出入，评阅时会被逐条追问，因此报告需要一节集中说明。

## 做了什么

1. 在 `reports/analysis/urban_expansion.md` 追加第 10 节；
2. 在 Word 报告新增第 7 章（原「成果交付清单」顺延为第 8 章）；
3. 为使「22 维 vs 19 维」有当前数据支撑，重跑了 22 维对照实验。

## 22 维对照实验（本轮新做）

早期结论（`2026-11-09-feature-19dim-22dim-comparison.md`）是在 **2 月冬季影像 + 自动候选样本** 上得到的，不能直接用于当前夏季 + 人工样本的口径。本轮在隔离工作区 `F:\rs-ablation\22dim` 重跑：

- 输入：当前 `sr_30m.tif` / `valid_sr_30m.tif` / `labels.gpkg`（未改动任何正式成果）；
- 配置：`project_22.toml`（在 19 维 order 末尾追加 `elevation, slope, twi`）；
- 环境变量把 `RS_DATA_ROOT` / `RS_OUTPUT_ROOT` / `RS_REPORT_ROOT` 指向隔离目录；
- 两期各跑 features → samples → classify → evaluate。

### 结果

| 特征集 | 1992 OA | 2021 OA | 1992 建成区 | 2021 建成区 |
| --- | ---: | ---: | ---: | ---: |
| 19 维（官方） | **0.9247** | 0.8676 | 21.4 km² | 110.42 km² |
| 22 维（含地形） | 0.9028 | **0.9056** | 20.59 km² | 115.50 km² |

地形重要度：1992 `elevation` 0.0055（第 16 位）；2021 `elevation` 0.0705（第 5 位）。

### 结论修正

- 旧结论「地形是空间位置代理、必然拉低精度」**在当前数据上不成立**；
- 真实情况是**两期方向相反**：2021 加地形提升 3.8 个百分点，1992 下降 2.2 个百分点；
- 因两期必须同一特征集，方向不稳定即不采用，官方口径维持 19 维；
- 已在该旧文档顶部加复核声明，指向本节。

## 归档

`outputs/variant_22dim_2026-11-10/`：两期 final 栅格、evaluation/training JSON、`project_22.toml`。

## 未做的事

- 未改动任何正式分类、统计与既有报告数字；
- 未计算 Kappa；
- 未实现 OBIA/Stacking/DenseCRF/GeoDetector/LEI——报告中如实写「未实现」，不宣称等价替代。

## 补充：PIFs 相对辐射归一化诊断

模块 A 里原本标记「未做」的 PIFs 归一化，同日补做了诊断（`tools/imagery/calibration/pif_radiometric_check.py`）：

- 伪不变点：两期同地类的斑块内部像元（稳定硬化 3343、稳定水体 215；稳定植被 46828 仅作交叉核对）；
- 指数偏差（2021−1992）：硬化组 NDVI −0.0195、NDBI +0.1032、MNDWI −0.0913、BSI +0.0528；
- 逐波段线性回归 R² 仅 0.12—0.44、斜率 0.15—0.43，**强行套用会使全区 NDVI 偏差由 −0.0441 恶化到 −0.2020**，
  `NDVI ≥ 0.66` 面积从 195.3 km² 掉到 0；
- 决定：不写回归系数、不改写影像；方案这一步交付「诊断结论」而非「校正影像」。

产物：`reports/accuracy/pif_radiometric_check.{md,json}`、`outputs/maps/pif_radiometric_check.png`。
