# 新都两期不透水面：先做标签，再比较模型

## 单模型对照与输入维度

前端默认对照 MLP 神经网络和 KNN，逻辑回归可在两侧下拉框选择。四类任务以每个 SLIC 对象的 22 项特征均值为输入，包括 6 个反射率波段、7 个指数、3 项共生矩阵纹理、2 项邻域统计及 4 项地形水文变量。不透水面任务使用 17 项像元特征，包括 6 个波段、4 个指数、6 个邻域均值和 1 个近红外邻域标准差。三个模型共享各自任务的训练数据，标准化参数仅由当次训练集拟合。

| 分类器 | 学习方法 | 2021 年 30 m 四类留出 OA | 2021 年不透水面强制分类误报 / 漏报 |
| --- | --- | ---: | ---: |
| MLP | 单隐层 32 个 tanh 神经元，L-BFGS 优化，类别平衡 | 56.30% | 32 / 16 |
| KNN | 标准化特征空间中 7 个邻居按距离加权 | 68.25% | 56 / 9 |
| 逻辑回归 | 直接学习原始输入的线性判别边界，类别平衡 | 73.28% | 47 / 12 |

四类 OA 使用 12,326 个留出像元。不透水面误报、漏报来自训练区 1,498 个弱标签点的空间四折预测。页面同时给出 0.65 阈值筛选后的共同可判点结果。单模型展示次序只决定打开页面时的对照视图，独立主盲判仍待人工确认。训练和发布见[前端操作说明](../web/README.md)。

## ExtraTrees 对照与高校训练候选

打开前端的「不透水面分类」，在左右下拉框分别选择 ExtraTrees 与邻域 RF。中间按钮交换左右。原始对照结果目录为 `outputs/impervious/xindu-extra-trees-v3/`，新增单模型的完整批次为 `outputs/impervious/xindu-single-models-v4/`。比较沿用 `xindu-20261126-v1` 冻结的训练点和空间四折。候选点另存于 `data/processed/impervious/xindu-university-v1/`，均未参与本次训练或评价。

ExtraTrees 与邻域 RF 共用六波段、四个指数和七项邻域统计。每次分裂时，ExtraTrees 在抽到的特征上随机生成阈值，再选出能最大程度降低基尼不纯度的切分。每棵树使用当前训练折的全部点。两种森林各用 240 棵树，最小叶节点为 2，按类别平衡权重。A、B2、C 三模型一致图沿用原来的成员。方法依据见 [Geurts 等的原论文](https://doi.org/10.1007/s10994-006-6226-1) 和 [scikit-learn 分类器文档](https://scikit-learn.org/stable/modules/generated/sklearn.ensemble.ExtraTreesClassifier.html)。

| 训练区弱标签折外预测 | 共同评价点 | 邻域 RF 误报 / 漏报 | ExtraTrees 误报 / 漏报 |
| --- | ---: | ---: | ---: |
| 1992，全部二选一 | 118 | 2 / 1 | 1 / 0 |
| 1992，双方均通过 0.65 阈值 | 113 | 0 / 0 | 0 / 0 |
| 2021，全部二选一 | 1,498 | 57 / 14 | 62 / 8 |
| 2021，双方均通过 0.65 阈值 | 1,415 | 31 / 3 | 31 / 3 |

2021 年强制分类时 ExtraTrees 少漏 6 点，多误报 5 点。拒判后，两个模型分别有 1,433 个可判点，但各有 18 个点仅本模型可判。页面上方按共同可判点比较误报与漏报，下面的表按各方案自身可判点计算指标。切换判定口径时，单年分类图和折外评价同步切换；两期变化统计和 GeoTIFF 下载均按 0.65 出图阈值提供。独立主盲判尚无确认标签，裸土、工地和收割农田的实际误报率待核实。

### 高校公开数据如何用于训练

| 产品 | 数据与出处 | 本项目筛选规则 |
| --- | --- | --- |
| 清华大学 CACD-v1 | 1992、2021 年耕地图，30 m，EPSG:4326。[论文](https://essd.copernicus.org/articles/16/2297/2024/) · [扩展版数据](https://zenodo.org/records/16927779) | CACD = 1 与 CLCD = 1 共同支持耕地。CACD = 0 仅用作排除耕地的一项条件。 |
| 武汉大学 GISA-new | 30 m，EPSG:4326，首次检测到不透水面的年份。[论文](https://doi.org/10.1016/j.isprsjprs.2024.12.023) · [编码表](https://zenodo.org/records/14848113/files/README.txt?download=1) | 当年首次检出的位置剔除。1992 年排除编码 10，2021 年排除编码 39。不透水候选要求更早已检出、CLCD = 8、CACD = 0。耕地候选要求截至当年未检出。 |
| 同济大学 PDLC | 2021 年约 2 m，EPSG:4326。按行政索引提取 200、1501、1514 三个单元。[数据及类别表](https://zenodo.org/records/17231974) | 拼接后按 30 m 格内面积聚合。已知类别覆盖率至少 99%，道路和建成区之和或耕地占比至少 80%，才支持对应类别。 |

三个新增产品的数据记录均标注 CC BY 4.0。全国图及全球分幅使用远程字节范围读取，保存新都原生窗口。同济 PDLC 按 ZIP 目录提取覆盖区并核对成员 CRC。来源文件在 `data/raw/reference_maps/raster/university/`，本机窗口和切片的 SHA-256、冻结划分哈希见候选目录的 `audit.json`。跨产品共享 Landsat 或已有分类图信息，地图一致性只用于取样。另可参考成都理工大学包含新都区的[近郊土地覆盖样本自动生成研究](https://hebeu.alljournals.cn/natural/article/html/20260506)，本次未取得该文的逐点人工标注。

候选图层只在冻结训练区抽样，剔除 QA 无效点和已有训练点、训练难例的 3×3 邻域。四邻接斑块内部每块最多抽 3 点。1992 年筛得 41 个不透水候选和 124 个耕地候选，覆盖 42 个空间块。2021 年分别为 375 个和 2,328 个，覆盖 117 个空间块。

用 QGIS 打开候选目录的 `training_review.qgz`。切换到对应年份的样本图层和影像，`suggested` 为地图建议，1 表示不透水，2 表示耕地负例。确认实际地表后填 `review_code`（1 不透水、2 非不透水、0 不确定），并在 `evidence` 记录同期影像或其他判读依据。此库仅用于补充训练候选。主盲判仍在原 `blind_review.qgz` 中进行。

在项目根目录激活环境，按以下命令复算到新目录。论文数据候选和分类对照可分别生成。

```powershell
. .\activate-rs-city.ps1
python -B -m rs_urban.impervious run --batch data/processed/impervious/xindu-20261126-v1 --output outputs/impervious/extra-trees-repeat
python -B tools/web/publish_impervious.py outputs/impervious/extra-trees-repeat
python -B tools/samples/candidates/university_labels.py --batch data/processed/impervious/xindu-20261126-v1 --out data/processed/impervious/university-repeat
```

## 2026-12-10 分类对照与核查成果

在前端的「不透水面分类」页可以切换年份，查看两期三模型一致性图、训练区空间折外诊断、全区图上变化和街镇复核清单。结果目录为 `outputs/impervious/xindu-20261210-v2/`。本次沿用 11 月 26 日冻结的样本、44 个留出块及 240 个主盲判点。两期各有 0 个已确认的独立主盲判点。

**怎样比较。** 每期单独训练，训练区弱标签按空间块划四折。每个点只在所在块未参与拟合时获得验证预测，训练折再剔除与验证折同一来源斑块的点。四种单模型共用相同验证点和折，预测、折号、类别和斑块号见 `weak_oof_predictions.csv`。A、B2、C 分别为光谱 RF、邻域 RF 和邻域 XGBoost。D 沿用 B2 的特征和模型参数，但两类各占总训练权重的一半，同类斑块等权，每个斑块的权重再均分给其中的样本。E 取 A、B2、C 的出图共识，三者对同一类别的分数均达到 0.65 时才赋类，其余有效像元标记待判。E 没有额外训练参数。

| 方案（按出图口径） | 1992 弱标签误报 / 可判点 | 2021 弱标签误报 / 可判点 | 两期全区可判面积占比 |
| --- | ---: | ---: | ---: |
| A 光谱 RF | 1 / 114 | 44 / 1,431 | 83.31% |
| B2 邻域 RF | 1 / 116 | 36 / 1,433 | 82.64% |
| C 邻域 XGBoost | 2 / 118 | 41 / 1,475 | 91.73% |
| D 斑块等权 RF | 1 / 115 | 44 / 1,432 | 80.11% |
| E 三模型一致 | 1 / 113 | 28 / 1,397 | 75.94% |

每期验证点总数分别为 118、1,498。表中分子是非不透水弱标签被判为不透水的点数，分母是本方法给出确定类别的全部点数。查准率、查全率、F1、混淆计数、缺测和拒判数见 `weak_oof_metrics.csv`。这些点来自地图共识区域，难以代表裸土和工地。独立判读填回后，`block_classification_scores.csv` 评价强制二选一，`block_published_map_scores.csv` 评价交付图的实际判定，并单列共同可判点上的 F1；`block_gain_scores.csv` 单独评价新增。盲判点的位置与冻结设计逐点核对。

**怎样使用分歧图。** A 判新增 74.36 km²，其中 E 也判新增 60.56 km²。其余 13.80 km² 是人工复核范围。优先核查新都街道 2.62 km²、石板滩街道 2.43 km²、新繁街道 2.42 km²。打开 `gain_review.tif`，编码 1 为一致新增，2 为基线新增待复核，0 为其他，255 为区外。街镇面积按真实边界相交加权，见 `gain_review_by_unit.csv`。独立误报率和真实扩张面积仍待判读。

**人工补样顺序。** 本机结果目录中的 `training_review_order.csv` 只给训练区待判点排序。每个空间块轮流取一个点，块内优先取 A、B2、C 分歧大、接近判别边界的位置。表中保留年份、点号、空间块、坐标与顺序；由判读者在原 QGIS 点层按同期影像填写地类和依据。这份有目的的抽样只用于训练，不计入独立精度。

**复算并发布。** 在仓库根目录激活项目环境后，执行下列命令即可从冻结输入生成一个新实验并加入当前发布清单。输出目录应为新目录。

```powershell
. .\activate-rs-city.ps1
python -B -m rs_urban.impervious run --batch data/processed/impervious/xindu-20261126-v1 --output outputs/impervious/xindu-repeat
python -B tools/web/publish_impervious.py outputs/impervious/xindu-repeat
npm.cmd --prefix web run build
python -B src/serve_web.py
```

重新导出四类成果时可用 `tools/web/export_web_results.py --impervious-run outputs/impervious/xindu-20261210-v2` 一并挂载二分类实验。下文记录 11 月 26 日首批样本及实验。

这是独立的 30 m 二分类实验。裸土、未硬化工地、收割后的农田即使很亮，也不能按建设用地直接编码；工地中已硬化的部分要按当期证据判。原四类交付及其网页批次继续保留。

## 从哪里打开

- 样本批次：`data/processed/impervious/xindu-20261126-v1/`。打开 `blind_review.qgz`，可查看 Landsat、同季 Sentinel-2 真彩色影像、留出主样本和训练／留出困难点。这个工程不加载预测图、CLCD 或抽样层编号。
- 标签来源：`weak_training.gpkg` 的 `weak_1992`、`weak_2021`，每点有行列、投影坐标、观察日期、空间块、斑块、来源、票数和源图原始类别。2021 WorldCover 的 **11 类比例**另存为 `worldcover_class_fractions_2021.tif`，波段名称为原类别码。
- 冻结设计：`frozen_blocks.gpkg`、`spatial_split.tif`、`frozen_holdout_design.csv`。设计 CSV 含参考地图抽样层，只供复盘与后续估计，盲判时不打开。各层等量抽样，直接汇总样本比例不能代表全区。
- 实验成果：`outputs/impervious/xindu-20261126-v1/`。A 和 C 有两个年份的 GeoTIFF 与成套 SHP，B2 有两期分类 GeoTIFF；各法有变化图。可查 `township_change.csv`、`season_sensitivity.csv`、`block_classification_scores.csv`、`block_gain_scores.csv`。目前精度表留空，因为没有独立判读标签。

## 数据和口径

| 像元标签来源 | 本批接入 |
| --- | --- |
| [CLCD 1985—2024](https://zenodo.org/records/15853565) | 1992、2021，30 m Albers 等积投影原图的新都原生窗口。发布文件 MD5 可从 Zenodo 查到；此次读取远程窗口，记录本机窗口 SHA-256，未声称校验整幅全国原图。编码 8 为不透水。 |
| [GLC_FCS30D](https://essd.copernicus.org/articles/16/1353/2024/) | 1990、1995、2021，EPSG:4326 的 E100N35 图块。读取 [v2 的 COG 镜像](https://source.coop/portolan-mirrors/glc-fcs30d)；编码 190 为不透水。1990、1995 是稳定性证据，不当作 1992 当天真值。 |
| [ESA WorldCover](https://esa-worldcover.org/en/data-access) | 2021 v200，EPSG:4326、约 10 m，N30E102 图块。把各类别指示图按覆盖面积聚合到 30 m；至少 99% 已知覆盖，且不透水比例 ≥80% 或 ≤20% 才投正票或负票。 |
| [GAIA](https://developers.google.com/earth-engine/datasets/catalog/Tsinghua_FROM-GLC_GAIA_v10) | 仅可用于复核优先级。年度转化无法确认 1992-09-01 当天状态；本批没有使用该产品图层，也没有给它训练票。 |
| [Sentinel-2 L2A](https://registry.opendata.aws/sentinel-2-l2a-cogs/) | 2021-08-02，距主场景两天。四个图块的 TCI 按 SCL 掩膜后拼为 EPSG:32648、10 m RGB，覆盖研究区约 96.28%。仅供同季判读；原图块 ID、时刻和 URL 见影像旁的 `sentinel2_20210802_sources.json`。 |

对类别进行最近邻配准，只有各源一致才生成二分类弱标签。弱标签从 3×3 邻域同类的斑块内部抽取，四邻接定义斑块，每斑最多 6 点，斑块内点间距至少 3 像元。先冻结约 2 km 空间块，对留出块周围 90 m 内的训练像元一并剔除。两期固定使用同一空间留出范围。

| 项目 | 1992 | 2021 |
| --- | ---: | ---: |
| QA 有效且一致的不透水候选格 | 8,346 | 78,153 |
| 实际弱标签：不透水／非不透水 | 90／28 | 626／872 |
| 有训练点的空间块 | 30 | 113 |
| 有训练点的原共识斑块 | 50 | 500 |
| 严格森林／乔木交集候选 | 0 | 0 |

以上是本批实际版次、对齐、有效域和 WorldCover 纯度阈值下的结果，不能与不同规则的原候选数量直接比较。1992 年非不透水点极少，大片连通农田不能由重复抽取来提高独立样本量。冻结 44 个留出块，主盲判 240 点，两期分别另有 50 个留出难点和 120 个待补训练难点。

影像按每景 MTL 核验产品号、时相、逐波段乘数和偏移。先按 QA_PIXEL、QA_RADSAT、DN Fill 剔除云、阴影、雪和所选波段无效值，再对连续反射率做双线性投影；QA 用最近邻。按 [USGS L2 说明](https://www.usgs.gov/faqs/how-do-i-use-a-scale-factor-landsat-level-2-science-products)生成蓝、绿、红、近红外、SWIR1、SWIR2。比例为公共 AOI 栅格内像元比例；街镇表另外按真实边界对边缘像元面积做相交加权。

| Landsat 日期 | 整景云量（MTL） | 与 1992-09-01 共同 QA 有效 |
| --- | ---: | ---: |
| 1992-09-01 | 1.00% | — |
| 2021-07-31 | 39.19% | 98.31% |
| 2021-02-05 | 0.42% | 99.77% |

如要求整景云量严格低于 8%，7 月景不满足；冬景满足该条。冬夏对照在两景均能训练的同一批 1,492 个弱标签点分别训练 RF，1992 图固定。两种变化图同时可判的范围约占全区 77.93%；此范围内，新增判定翻转了 21.62 km²。这个数说明季相影响不能忽略，不能直接当新增面积。

优先检查翻转面积较大的新都街道（4.34 km²）、斑竹园街道（3.88 km²）、新繁街道（3.51 km²），再结合 `season_sensitivity.csv` 中各街镇共同可判覆盖率安排复核。不要仅凭冬夏两套全区新增总量接近而略过这些位置。

## 模型和变化怎么读

| 方法 | 训练数据与特征 | 本批 |
| --- | --- | --- |
| A：RF | 弱标签；共同六波段、NDVI、MNDWI、NDBI、BSI | 已跑 |
| B1：RF + 困难负样本 | 保持 A 特征，只加有同期依据的裸土、施工裸地或收割农田 | 等人工确认 |
| B2：RF + 邻域 | 在 B1 样本的基础上加 3×3 六波段均值和 NIR 标准差，QA 无效邻居不参与 | 先按纯弱标签跑，能对照邻域，还不能评估人工补样效果 |
| C：XGBoost | 与 B2 相同的样本、特征、空间块、分年训练、类别权重 | 已跑；待独立盲判比较 |

模型不读坐标、CLCD、GLC、WorldCover 或 Sentinel-2 特征。分类图编码：1 不透水、2 非不透水、3 低置信度、0 区内缺测、255 区外。0.35–0.65 为固定拒判区间；树模型分数不是校准概率。变化图编码：1 稳定非不透水、2 新增、3 减少、4 持续不透水、5 至少一期低置信度、0 至少一期缺测、255 区外。两期可判才进入四类变化。低置信度不会并入未变化。

全区与九街镇面积闭合。三种方法的新增、减少和拒判规模差异明显；XGBoost 拒判面积较小不能证明误报较少。当前只给图上面积与覆盖率，不做面积校正、置信区间或正式模型排名。

## 人工只需要补什么

1. 在 `blind_review.qgz` 依次查看 `holdout_blind` 与两张 `holdout_difficult_*`。按时相依据填写 `ref_1992/ref_2021`（1 确认不透水、2 确认非不透水、0 不确定）和 `evidence_年份`。留出点不参加训练。缺乏 1992 同期证据时保留不确定。
2. 查看两张 `training_difficult_*`。对于确认的不透水负样本，`cover_年份` 用 `bare`、`construction` 或 `harvest`。三种标签仅分类地表状态，例如已硬化的工地不填负样本。森林／乔木若将来做多类版，需另行判读。
3. 保留点 ID、行列与图层名。建议编辑 `review_points.gpkg` 的副本，运行时通过 `--review` 指定。确认标签后，代码对相同可判点报告 CLCD、RF、XGBoost 的查准率、查全率、F1，另算困难负例误报及变化新增的查准率／查全率。分块与合并行都是已判样本上的诊断，不能替代设计加权全区精度与面积估计。

## 复算

在库根目录激活环境。代码在 `src/rs_urban/impervious/`，配置在 `configs/impervious.toml`。依赖安装入口为 `requirements.txt`。重做时用新批次路径，避免覆盖已冻结的样本。

```powershell
. .\activate-rs-city.ps1
python -B -m rs_urban.impervious prepare --batch data/processed/impervious/xindu-v2
python -B -m rs_urban.impervious run --batch data/processed/impervious/xindu-20261126-v1 --review F:/路径/review_points.gpkg --output outputs/impervious/xindu-reviewed-v1
```

准备阶段的 `preparation.json` 保存影像产品号、SHA-256、标签源 CRS 与文件哈希、训练点数和冻结材料哈希。设计参照 [空间分块验证](https://doi.org/10.1111/ecog.02881) 和 [土地变化面积与精度评估](https://doi.org/10.1016/j.rse.2014.02.015)；本批还没有足够人工样本用于两期面积误差校正。
