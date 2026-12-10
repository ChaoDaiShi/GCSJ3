# 新都区优化版遥感分类多阶段并发开发文档

**计划版本 `0.1` · 2026-11-10 · 对应发布类型 `xindu_optimized_4class`**

本计划供分类、样本、测试和成果发布人员认领任务。目标是交付 1992 年 30 m、2021 年 30 m 和 2021 年 15 m 的四类分类成果，以及两期 30 m 的三模型对照和独立精度报告。开发分为样本、分割、模型、后处理、评价和发布等工作线，先约定共同接口，再用固定小型测试数据各自开发，最后由集成人员串起真实数据链。

本文中的新路径、函数签名、参数和命令是开发约定，工作包均待实施。并发指团队成员可以同时开发不同文件，按依赖交接产物。执行范围止于分类成果及其对下游的交接。影像定标、全色融合与特征生产由上游负责，街镇扩张、LEI、洪涝和其他专题由下游负责。

## 1 当前基线与范围

| 事项 | 当前项目 | 优化分类开发目标 |
| --- | --- | --- |
| Python 入口 | `src/03_classify.py` 调用 `src/rs_urban/classify.py` 的 `train_predict()`，使用五类、十维特征、随机森林 | 在 `src/rs_urban/optimized_classification/` 内建立四类独立入口和产物目录，避免写入首版成果 |
| 样本与评价 | `samples.py` 按地块组划分，`evaluate.py` 对首版原始图和最终图作留出评价 | 冻结四类人工 ROI、CVA 迁移及独立留出集，使用固定四类顺序输出 OA、Kappa 与逐类指标 |
| 影像与网格 | 两期影像登记为 L1T/L1TP，现有 SR 流程选择 Level-2。首版 15 m 全色图用于展示 | 30 m 公共网格直接分类。2021 年另在经过校准的 15 m 特征网格上独立训练与推理 |
| 当前真实输入 | 2026-11-10 检查的两期 Level-2、两期样本及 2021 区界和街镇正式输入目录均无有效文件；模型、栅格和表目录无分类产物 | 数据负责人核验实际输入后启动真实批次，登记来源、网格、样本与运行证据 |
| 前端交付 | [优化版后端接口草案](../../08-backend-api.md)已定义 `accuracy`、`provenance`、图层和文件索引 | 交付可被静态发布包引用的分类 JSON、图层与下载文件。全项目入口清单由成果发布负责人汇总 |

首版的 `configs/project.toml`、`src/03_classify.py`、五类代码和成果路径继续作为首版基线。复用已经与类别数无关的分块读写、网格解析、混淆矩阵和矢量求交函数。复用首版矩阵函数时显式传入 `[1,2,3,4]`；四类空指标规则及 Kappa 由本模块负责。

## 2 所有工作包遵守的契约

### 2.1 类别与有效像元

| 编码 | 类别 | 标注判定示例 |
| --- | --- | --- |
| 1 | 城镇及建设用地 | 连片居民地、工商业硬化地面、交通设施。施工裸土需有建设地块证据 |
| 2 | 耕地 | 水田、旱地、菜地、设施农业。有耕作证据的冬闲裸田仍属于耕地 |
| 3 | 林草植被 | 林地、竹林和草地。林盘乔竹冠与硬化聚落按目标像元或对象的判读证据标注 |
| 4 | 水体 | 河流、坑塘和库区的实际水面。出露河漫滩按实际覆盖判读 |
| 0 | NoData | 区外、被质量掩膜剔除或缺所需观测的像元。参与评价的有效像元必须落在 1 至 4 类 |

真实采样前由样本负责人和科学复核人签署四类判读表，对无建设证据的裸地、出露河漫滩、林盘混合像元及不确定地块给出本研究区的具体判据。难判 ROI 先退出训练和留出候选，由复核人处理。四类最终图只使用 1 至 4；首版的第 5 类和外部土地覆盖编码须经明确映射后才可进入样本。

### 2.2 网格和上游输入

`GridKey = (year, resolution_m)` 仅允许 `(1992,30)`、`(2021,30)`、`(2021,15)`。两期 30 m 使用 `grid_30m`，同一 `EPSG:32648`、范围、宽高、仿射和像元原点。`grid_15m` 使用同一外包框，宽高各为两倍。2021 年两个分辨率各自生成样本定位、对象与模型。跨期变化仅消费两期直接预测的 30 m 最终图及各自的有效掩膜。

上游分类输入统一位于 `$RS_DATA_ROOT/processed/optimized_classification/`。若实际预处理产物存放在其他目录，由上游按下表组织这一交接目录。

| 文件 | 约定 |
| --- | --- |
| `grids/grid_{resolution_m}m.json` | 沿用 [首版公共网格契约](../../03-contracts.md) 的 `crs`、`bounds`、`resolution`、`width`、`height`、`transform` |
| `{year}/{resolution_m}m/features.tif` | Float32，22 波段，NoData `-9999`，每个波段写入特征名，顺序固定 |
| `{year}/{resolution_m}m/valid_features.tif` | Byte，`1` 有效、`0` 区内缺测、`255` 区外，NoData `255`。三个 30 m 对照模型使用完全一致的 `mask == 1` |
| `{year}/{resolution_m}m/features.json` | `feature_schema_id`、`feature_names`、`grid_id`、`source_ids`、`radiometry`、`parameters`。记录特征公式、纹理窗口、TWI 与河网来源，以及 15 m 每波段数据来源 |
| `common/rrn_1992_30m.tif`、`common/rrn_2021_30m.tif`、`common/valid_rrn_30m.tif` | 同一 30 m 网格的六波段 RRN 结果和共同有效掩膜，供 CVA 使用。两期波段顺序一致，掩膜值 `1` 为可比 |
| `reference/clcd_1992_30m.tif`、`reference/clcd_1992_mapping.json` | 已核验来源、年份为 1992 的 CLCD，类别栅格以最近邻对齐。映射文件提供 `source_id`、`reference_year` 和 `class_map`，不能可靠对应的类别映射为 `null` |
| `boundaries/xindu_2021.gpkg` | 经核验的 `study_area` 面，EPSG:32648，供地图裁切和矢量交付 |

建议冻结的 `feature_schema_id=xindu_f22_v1` 分五组。特征口径以冻结后的配置和上游元数据共同定义，训练、预测和发布读取同一波段顺序。

| 波段位置 | 内容 | 上游需固定的计算口径 |
| --- | --- | --- |
| 1–6 | `blue, green, red, nir, swir1, swir2` | 六个校准反射率波段。15 m 交接记录哪些波段实际锐化、哪些从 30 m 重采样，以及各自的辐射域 |
| 7–13 | `ndvi, savi, mndwi, ndbi, ui, bsi, ibi` | 七种指数，SAVI `L=0.5`；配置登记所用公式和零分母处理，缺测随掩膜传递 |
| 14–16 | `glcm_contrast, glcm_variance, glcm_entropy` | NIR 的 5×5 窗，16 级量化，四个 1 像元方向的对称 GLCM，逐方向归一后求平均；方差取灰度边缘分布方差，熵用 `log2` |
| 17–18 | `nir_mean, nir_std` | 同一 5×5 窗的 NIR 有效像元均值和总体标准差 |
| 19–22 | `elevation_m, slope_deg, twi, river_distance_m` | 高程与河距用米，坡度用度，TWI 无量纲，河距为统一投影下的欧氏距离 |

GLCM 量化建议以 `[0,1]` 等宽区间截断量化索引，`1` 进入最后一级，保留原始反射率波段值。纹理只统计窗内有效像元和有效共现对，对有共现对的方向求均值。窗内没有有效共现对时纹理记为缺测。两个分辨率分别使用各自的像元窗口，元数据登记其实际地面宽度。2021 年 15 m 必须收到用于分类的六波段与派生特征。只有首版 RGB 融合图时，将该分类分辨率标为缺输入。

### 2.3 样本与留出边界

1. 在 `$RS_DATA_ROOT/samples/optimized_classification/{year}/labels.gpkg` 的 `labels` 图层维护 `roi_id: string`、`group_id: string`、`class_id: integer`、`year: integer`、`source_id: string` 和 `geometry`（Polygon/MultiPolygon，EPSG:32648）。同一地块跨年份和分辨率复用同一全局 `group_id`。相邻、重叠或来源相同的 ROI 由样本负责人合并为同组，记录分组依据。
2. 先按空间组划分训练约 70%、独立留出约 30%，取整和逐类分布记录在分割清单。`split.json` 含 `sample_version`、`split_id`、`seed=42` 和 `groups`，其中 `groups[group_id]` 为 `train` 或 `holdout`。训练内使用同一 `split_id` 再生成五个分组折，所有需要拟合的折均含四类，独立留出每年每类至少两个可用地块组。附件建议 2021 年每类至少 400 个 ROI，作为采样建设目标并记录实测数量。
3. CVA 只从 2021 年训练组内取候选。在共同有效的 RRN 网格上算六波段差值的欧氏模长，在候选训练像元上求第 30 百分位（线性插值）。候选满足 `模长 ≤ 阈值` 且 `映射后的 1992 CLCD 编码 == 2021 ROI 编码` 才进入 1992 年训练。保留来源 ROI 与全局组号，独立 1992 留出标签来自人工解译及可审查的历史参考。
4. 采样负责人只向模型人员交付 `train_pixels.csv` 和没有类别字段的 `holdout_mask.tif`。评价人员保管 `holdout_pixels.csv`，在模型、阈值、输出图冻结后才读取。整景推理可使用研究区的无标签影像。任何接触留出足迹的超像素排除在对象训练之外。一个超像素只接受一个训练组且标签一致的训练像元，混合组对象不用于训练。像元与对象的排除数量写入报告。
5. 三个 30 m 模型在每年使用同一组划分和同一批最终独立评价像元。每个采样坐标按像元中心落点判定。先用统一有效掩膜固定可评价点，之后三模型不得分别筛点。模型在固定评价坐标输出 `0` 或超出 1 至 4 时，该组图无完整评价，记录坐标并交回模型负责人。

`train_pixels.csv` 列为 `sample_id,group_id,row,col,class_id,origin,source_roi_id`，其中 `origin` 为 `manual` 或 `cva_transfer`。`holdout_pixels.csv` 同表头，`origin` 固定 `manual`。行列从 0 起，`sample_id` 在一个 `GridKey` 中唯一。像元特征从固定栅格按坐标读取。对象表 `train_objects.csv` 表头为 `segment_id,group_id,class_id,valid_pixel_count` 后接 22 个特征列，模型只从这张表训练 Stacking。`holdout_mask.tif` 与目标网格对齐，`1` 表示冻结留出 ROI 覆盖足迹，其他位置为 `0`。

### 2.4 算法与成果口径

| 模型或中间阶段 | 工作口径 | 对外 ID |
| --- | --- | --- |
| SVM 对照 | 两期各自使用前 6 波段、训练组像元和 `StandardScaler → SVC(kernel=rbf,C=10,gamma=scale)`，整景分块预测 | `svm_6band` |
| RF 对照 | 两期各自使用前 13 波段（六波段加七指数），300 树、`min_samples_leaf=2`、`max_features=sqrt`、`class_weight=balanced_subsample`、种子 42 | `rf_indices` |
| SLIC 对象 | NIR/Red/Green 假彩色通道，`convert2lab=False`，仅在有效掩膜内分割，`compactness=15`、`start_label=1`。目标对象面积 5400 m²，`n_segments=max(1,round(有效像元面积/5400))` | 内部阶段 `segments` |
| Stacking | 每个对象对 22 波段取有效像元均值，RF、LightGBM、CatBoost 为基学习器，逻辑回归为二级模型。用按地块组预生成的五折索引拟合折外概率 | 内部阶段 `stacking_objects` |
| DenseCRF 最终图 | 将对象四类概率写回有效像元。用 `-log(max(P,1e-6))` 作为一元项，加空间与光谱成对势。仅有效像元参与整景推理 | `obia_stacking` |

Stacking 的初始参数沿团队执行方案作为开发起点。RF 300 树、`max_depth=18`、`class_weight=balanced`；LightGBM 300 轮、`learning_rate=0.05`、`num_leaves=31`；CatBoost 300 轮、`depth=6`、`learning_rate=0.06`；元模型 `LogisticRegression(C=1.0,max_iter=500)`。基学习器概率统一为 `[1,2,3,4]`，`StackingClassifier` 采用 `stack_method="predict_proba"` 与 `passthrough=False`，元模型接收 3×4 列。每个训练对象有且只有一次折外预测。传入物化好的折索引，整数 `cv=5` 本身不表达地块组隔离。种子、实际参数、依赖版本和折签名随模型记录。见 [scikit-learn StackingClassifier](https://scikit-learn.org/stable/modules/generated/sklearn.ensemble.StackingClassifier.html) 与 [分组交叉验证说明](https://scikit-learn.org/stable/modules/cross_validation.html#stratifiedgroupkfold)。

SLIC 先定义对象，Stacking 直接对对象行训练和预测。两个像元位于同一对象时，其 CRF 前概率应相同。单波段 `segments.tif` 用 UInt32、区外 `0`；四波段概率栅格用 Float32、NoData `-9999`，波段按 `[1,2,3,4]`。类别图用 Byte、NoData `0`，概率并列按类别顺序选最小编码。参见 [scikit-image SLIC 接口](https://scikit-image.org/docs/stable/api/skimage.segmentation.html#skimage.segmentation.slic)。

DenseCRF 使用通用 `DenseCRF(N,4)`，以行优先索引收集 `N` 个有效像元。空间项特征为 `(x/σs,y/σs)`，光谱项为 `(x/σb,y/σb,NIR/σr,Red/σr,Green/σr)`，`x,y` 为投影米坐标扣去网格原点，反射率直接取校准特征。首轮开发参数 `σs=90 m`、`σb=240 m`、`σr=0.10`，Potts 权重分别 `3` 和 `5`，迭代 `5` 次。地形与近河特征先作为 22 维输入，科学复核使用坡地和河漫滩的训练内错分样区核查是否需要单独规则。当前草案的正式方法为 `densecrf`，没有按坡度或河距硬改标签。额外规则必须作为新方法版本并用训练内证据评审后加入。见 [DenseCRF 论文](https://graphics.stanford.edu/projects/densecrf/densecrf.pdf) 与 [PyDenseCRF 通用成对势接口](https://github.com/lucasb-eyer/pydensecrf#generic-non-2d-densecrfs)。

配置参数由 C00 负责人冻结，公开评价前若有调整，依据训练内分组验证和训练内诊断窗口更新 `method_revision`，重做受影响的训练和制图。整景 CRF 的真实图幅内存和耗时在 G2 测量并登记。若当前依赖或资源无法完成整景推理，工作包记录阻塞，团队另行评审计算方案。独立瓦片 CRF 改变了全连接范围，不能作为同一方法的默认实现。

## 3 阶段依赖与文件归属

```mermaid
flowchart LR
    C00["C00 契约冻结"] --> C01["C01 测试夹具"]
    C00 --> C02["C02 特征接入"]
    C00 --> C03["C03 样本与 CVA"]
    C00 --> C04["C04 SLIC 对象"]
    C00 --> C05["C05 像元基线"]
    C00 --> C06["C06 对象 Stacking"]
    C00 --> C07["C07 DenseCRF"]
    C00 --> C08["C08 独立评价"]
    C00 --> C09["C09 成果导出"]
    C01 --> C10["C10 集成与分期调度"]
    C02 --> C10
    C03 --> C10
    C04 --> C10
    C05 --> C10
    C06 --> C10
    C07 --> C10
    C08 --> C10
    C09 --> C10
    C10 --> C11["C11 实景验收"]
```

图中表示**开发合并依赖**。C01 至 C09 拿到 C00 的冻结契约后可以同时开工，各自在自己的测试文件内使用最小数据。真实运行顺序另外列在第 5 节。C10 可同期写 CLI 调用与集成用例，但端到端合并以 C01 至 C09 各自交付为前提。

| 阶段 | 并发安排 | 进入下一阶段的门槛 |
| --- | --- | --- |
| P0 契约与环境 | C00 冻结方法和文件，样本负责人同时推进真实数据登记；负责 CRF 的成员可在有开发授权后做最小导入探针 | G0 参数表、分组协议、波段顺序和路径冻结；依赖状态有记录 |
| P1 并行实现 | C01–C09 各自开发。人员不足时可合并角色，仍按工作包独立提交和验收 | G1 每包通过对应单元验证，提交样例产物和读写说明 |
| P2 联调 | C10 接通夹具闭环；数据负责人准备真实输入；CRF 负责人测算真实图幅资源需求 | G2 两期 30 m 与 2021 年 15 m 的夹具闭环可复现，首版分类相关测试另行通过，实景依赖和计算环境齐备后进入 P3 |
| P3 真实分类 | C11 按 `GridKey` 并行训练和出图，1992 CVA 依赖 2021 训练样本与两期 RRN；独立评价由另一位成员完成 | G3 冻结的分类图和留出评价可审查，逐项记录通过、未达标、评价不完整和缺输入 |
| P4 交付 | C09 整理分类发布文件；评价负责人核对指标；下游人员抽查两期 30 m 网格和四类编码 | G4 接口字段、实际文件、批次记录一致，交付合格资源及限制说明 |

### 文件所有权

以下 `P/` 表示 `src/rs_urban/optimized_classification/`，`T/` 表示 `tests/optimized_classification/`。一个文件只由表中一个工作包写入。其他工作包提出修改需求，由所有者统一更新。

| 包 | 主责及复核 | 拟新增或维护的文件 |
| --- | --- | --- |
| C00 | 分类负责人／科学复核 | `P/__init__.py`、`P/contracts.py`、`configs/optimized_classification.toml`、`environment.yml`、`T/test_contracts.py` |
| C01 | 测试工程／集成 | `T/factory.py`、`T/test_fixtures.py` |
| C02 | 栅格输入／样本 | `P/inputs.py`、`T/test_inputs.py` |
| C03 | 样本标注与迁移／独立评价 | `P/samples.py`、`T/test_samples.py` |
| C04 | 分割与对象建模／Stacking | `P/objects.py`、`T/test_objects.py` |
| C05 | 对照模型／独立评价 | `P/baselines.py`、`T/test_baselines.py` |
| C06 | 集成模型／分割 | `P/stacking.py`、`T/test_stacking.py` |
| C07 | 空间后处理／栅格输入 | `P/postprocess.py`、`T/test_postprocess.py` |
| C08 | 独立评价／科学复核 | `P/evaluation.py`、`T/test_evaluation.py` |
| C09 | 分类交付／前端与分析负责人 | `P/export.py`、`T/test_export.py` |
| C10 | 集成／测试工程 | `P/__main__.py`、`T/test_pipeline.py` |
| C11 | 运行协调／独立评价与发布复核 | `$RS_REPORT_ROOT/optimized_classification/{run_id}/run-manifest.json` 与运行证据目录 |

当时拟以 `environment-optimized.yml` 单列优化版环境；后续统一由仓库根目录的 [environment.yml](../../../environment.yml) 声明，Windows 安装使用锁文件。C00 负责核验 Python 3.11、GDAL/Rasterio、scikit-learn 及新增的 scikit-image、LightGBM、CatBoost 和 PyDenseCRF 组合，记录实际可复现版本。沿用 F 盘环境和缓存约定。Windows 环境的 PyDenseCRF 构建与导入是 G0/G2 的实测项。

## 4 工作包与交接

### 4.1 运行路径和函数签名

`R=$RS_OUTPUT_ROOT/optimized_classification/{run_id}`，`E=$RS_REPORT_ROOT/optimized_classification/{run_id}`，`K={year}/{resolution_m}m`。每个真实批次唯一 `run_id`，包含 ASCII 字母、数字、连字符或下划线。不同年份和分辨率写入不同的 `K` 目录。每阶段只写自己的文件。可复现调试与正式批次分别使用不同 `run_id`，跨阶段交接以磁盘文件为准。

| 工作包 | 公开函数签名 | 约定的输出 |
| --- | --- | --- |
| C00 | `GridKey(year: int, resolution_m: int)` | 统一数据类及配置 `CLASS_ORDER=(1,2,3,4)`。以下 `ctx: ProjectContext` 复用首版公共类型，`Path` 为 `pathlib.Path` |
| C01 | `make_case(root: Path) -> ProjectContext` | 生成离线测试输入、标签、参考与环境路径，写到测试提供的 F 盘根目录 |
| C02 | `load_inputs(ctx: ProjectContext, key: GridKey) -> Inputs` | `Inputs(key: GridKey, features: Path, valid_mask: Path, grid: Path, metadata: Path)`，只读取已存在的上游交接文件 |
| C03 | `freeze_split(ctx: ProjectContext, run_id: str) -> Path` | `E/samples/split.json`，全批次只生成一次 |
| C03 | `build_pixel_samples(ctx: ProjectContext, run_id: str, inputs: Inputs, split: Path) -> SampleFiles` | `R/K/samples/train_pixels.csv`、`R/K/samples/holdout_mask.tif`、`E/K/holdout/holdout_pixels.csv`、`E/K/sampling.json`；模型侧只接收 `SampleFiles(train_csv: Path, holdout_mask: Path)` |
| C04 | `build_objects(ctx: ProjectContext, inputs: Inputs, samples: SampleFiles, out_dir: Path) -> ObjectFiles` | `R/K/objects/` 下的 `segments.tif`、`object_features.csv`、`train_objects.csv`、`object_stats.json`。`ObjectFiles(segments: Path, features_csv: Path, train_csv: Path)` |
| C05 | `train_predict_baselines(ctx: ProjectContext, inputs: Inputs, samples: SampleFiles, out_dir: Path) -> dict[str, Path]` | `R/K/baselines/{model_id}.joblib`、`{model_id}.json`、`{model_id}.tif`，返回 `model_id` 到图件路径 |
| C06 | `train_predict_stacking(ctx: ProjectContext, inputs: Inputs, objects: ObjectFiles, out_dir: Path) -> StackingFiles` | `R/K/stacking/{model.joblib,model.json,folds.csv,probabilities.tif}`。`StackingFiles(model: Path, metadata: Path, probabilities: Path)` |
| C07 | `refine_classification(ctx: ProjectContext, inputs: Inputs, stacking: StackingFiles, out_dir: Path) -> Path` | `R/K/final/lulc_{year}_{resolution_m}m.tif` 和同目录 `postprocess.json`，返回最终栅格 |
| C08 | `evaluate_grid(ctx: ProjectContext, key: GridKey, maps: dict[str, Path], holdout_csv: Path, out_dir: Path) -> Path` | `E/K/evaluation/evaluation.json`、`confusion_{model_id}.csv`、`metrics_{model_id}.csv`，返回评价 JSON |
| C09 | `export_classification(ctx: ProjectContext, run_id: str, approved_keys: list[GridKey]) -> Path` | `R/publish/runs/{run_id}/accuracy.json`、`files/` 及 `classification-index.json`，返回索引路径 |
| C10 | `main(argv: list[str] \| None = None) -> int` | 阶段执行命令和退出状态，分派上述工作包 |

`object_features.csv` 表头为 `segment_id,valid_pixel_count` 后接 22 列特征，一行对应一个有效对象。`folds.csv` 为 `segment_id,group_id,validation_fold`，`validation_fold` 从 0 至 4。JSON 采用 UTF-8；`model.json` 至少登记 `model_id`、`year`、`resolution_m`、`feature_schema_id`、`feature_names`、`class_order`、`sample_version`、`split_id`、`method_revision`、`seed`、`parameters` 和 `library_versions`。对象训练还记录折清单，CRF 单独记录参数、有效像元数、运行时间和峰值内存。

以下验证命令均为未来开发后的验收方式。包负责人与复核人在合并前各读一次实测输出，填写证据路径。

### C00 冻结契约与运行环境

- [ ] 固定四类判读表、22 波段清单、网格签名、样本版本、初始模型参数、资源目录和编号；将参数集中到 `configs/optimized_classification.toml`。Python 公共类型在 `contracts.py` 定义一次。
- [ ] 用 `test_supported_grid_keys` 验证只接受三个允许组合，用 `test_feature_order` 验证波段数量、名称与类别顺序。执行 `python -m pytest tests/optimized_classification/test_contracts.py -q`，预期通过。
- [ ] 复核环境时记录解释器路径和包版本。以 4 节点、4 类已知输入完成一次 DenseCRF `setUnaryEnergy → addPairwiseEnergy → inference`，记录形状 `(4,4)`、有限概率和每列和约为 1。依赖实测状态记录在 G0/G2，失败时标明具体依赖及命令。

### C01 共享夹具与隔离目录

- [ ] 编写 `make_case()`，生成 48×48 的 30 m 网格和同边界 96×96 的 15 m 网格；两期特征包含四类可区分信号及有效、区内无效、区外三种掩膜值。每类 9 个空间组，夹具固定 6 组训练、3 组留出。同组不同年份及分辨率的空间足迹可追溯。
- [ ] 单独准备 CVA 的低变化、阈值并列、CLCD 类别不一致、留出组被排除四种候选。训练数据和独立评价数据使用不同文件。夹具仅供测试，真实发布清单不引用夹具文件。
- [ ] 执行 `python -m pytest tests/optimized_classification/test_fixtures.py -q`，预期三个输入组合可读、分组数与代码顺序一致，生成文件位于测试根目录。

### C02 接入特征和质量掩膜

- [ ] `load_inputs()` 按 `GridKey` 读取 22 波段、掩膜、网格和元数据。核对 CRS、范围、宽高、仿射、NoData、波段描述和顺序。逐块统计 `mask==1` 的有效数，核对全部 22 波段在这些像元上是有限观测。
- [ ] 执行 `python -m pytest tests/optimized_classification/test_inputs.py -q`。用已知坐标核对波段读取；将同宽高栅格平移一个像元、交换两波段，预期分别指出网格不一致与特征顺序不一致。15 m 输入用首版 RGB 文件时应报告缺少对应六波段与 22 特征交接。

### C03 空间分组、样本落点与 CVA

- [ ] 从两期 ROI 足迹生成唯一批次分组清单。按每组主类执行分层分配，同组包含多个类别时由样本负责人复核分组与各类覆盖。对 1992 年将 CVA 迁移像元加入训练侧；同坐标有已核验人工训练标签时保留人工标签，记录冲突与去重数。
- [ ] 逐网格按像元中心提取 `train_pixels.csv` 和独立 `holdout_pixels.csv`，生成不含标签的留出足迹掩膜。`sampling.json` 记录各类 ROI、组、落点、剔除像元、CVA 阈值、各拒绝原因与最终样本数。评价保管人记录可用于本批次的留出版本。
- [ ] 执行 `python -m pytest tests/optimized_classification/test_samples.py -q`。固定夹具断言跨年同组归属一致、30 m/15 m 不拆组；CVA 仅接收同类且不超过阈值的训练候选；掩膜中的 0、255 和留出来源不进入训练。

### C04 SLIC 分割与对象特征

- [ ] 对有效 NIR/Red/Green 运行 SLIC，写出 `segments.tif`，按对象 ID 汇总有效像元数及 22 个均值。以 `holdout_mask==1` 标记相交对象，再关联训练像元，依第 2.3 节筛出 `train_objects.csv`。
- [ ] 执行 `python -m pytest tests/optimized_classification/test_objects.py -q`。手工构造双对象标签验证均值，加入一个跨训练组对象和一个覆盖留出像元的对象，确认这两个对象仍参与整景预测但不进入训练表。掩膜无效位置的对象 ID 为 0。

### C05 两个像元级对照模型

- [ ] 使用同一 `train_pixels.csv` 在每期 30 m 分别提取前 6 与前 13 个特征。只在训练像元拟合缩放器和模型。沿用首版分块读写方式，用固定 `valid_mask` 输出 SVM 与 RF 四类图和各自元数据。
- [ ] 执行 `python -m pytest tests/optimized_classification/test_baselines.py -q`。对四类可分小栅格验证两模型编码、网格和 `NoData=0`；改变推理块大小，预测有效域应相同。训练接口只接收训练侧文件。

### C06 分组折外 Stacking

- [ ] 基于 `train_objects.csv` 用 `StratifiedGroupKFold(n_splits=5,shuffle=True,random_state=42)` 生成并保存折，按表的固定对象顺序传入折索引列表。检查每折训练组与验证组不交叉、训练部分四类齐全，汇总实际覆盖。空间组不足时记录所缺类别与组数，补样后再做五折。
- [ ] 训练三基学习器及元模型，输出模型和概率图。对 `object_features.csv` 生成每个对象的四类概率，按照对象 ID 回填到 `segments.tif` 的有效位置。
- [ ] 执行 `python -m pytest tests/optimized_classification/test_stacking.py -q`。断言每对象一次折外预测、每折训练验证无同组、概率顺序为四类，且同对象内概率逐像元相同。重载模型后用固定小表对照概率与类别。

### C07 有效域 DenseCRF

- [ ] 读入 4 波段概率与 NIR/Red/Green，按第 2.4 节构造一元项和两个成对势，以同一有效坐标顺序取值并回写分类结果。
- [ ] 执行 `python -m pytest tests/optimized_classification/test_postprocess.py -q`。零成对势的单元验证应与 `argmax` 一致；正权重夹具用固定概率检验光谱边界与空间平滑结果；输出有效域与输入掩膜完全一致。记录有权重的 CRF 参数确已被调用。
- [ ] 对真实尺寸和掩膜比例做运行资源测量，登记有效像元数、峰值内存和耗时。交接时附 `postprocess.json`，将 30 m 和 15 m 的结果分别报告。

### C08 独立评价与质量判定

- [ ] 按每年网格只读取一次冻结的独立留出文件，三张 30 m 图按完全相同的坐标依次取值，15 m 最终图单独计算。`holdout_id` 为对网格标识、样本版本和排序后的留出样本记录计算的 SHA-256，用于验证三模型对照集合一致。
- [ ] 计算四类混淆矩阵、OA、Kappa、每类 Precision、Recall、F1 和支持数。行是真值，列是预测。`OA=对角线和/N`，`Kappa=(OA−p_e)/(1−p_e)`，`p_e=Σ(行和×列和)/N²`；分母为 0 的 Kappa 为 `null`。逐类空值按[接口草案第 5 节](../../08-backend-api.md#5-分类精度与消融对比)。无有效评价点时记录不可评价，`evaluations` 中不填造数值。
- [ ] 评价 JSON 写 `{class_order,minimum_oa_exclusive,target_oa_exclusive,evaluations}`。每条记录按 API 写 `year,resolution_m,model_id,holdout_id,sample_count,group_count,oa,kappa,confusion_matrix,class_metrics,meets_minimum,meets_target`。最低门槛 `OA>0.75`，目标 `OA>0.88`。独立留出缺类时两判定为 `null`；留出每类不足两组作为证据不足另行登记，不能签 G3。SVM 和 RF 仅作对照，两判定均为 `null`。
- [ ] 执行 `python -m pytest tests/optimized_classification/test_evaluation.py -q`。覆盖 0.75 和 0.88 边界、无预测类别、缺真值类、Kappa 分母为零、共同评价坐标和 15 m 单独列示。夹具矩阵 `[[9,1,0,0],[1,9,0,0],[0,0,9,1],[0,0,1,9]]` 的 OA 为 0.9，Kappa 约为 0.8666666667。

### C09 下载 图层和前端接口交付

- [ ] 将签认的最终图复制为 `files/lulc_{year}_{resolution_m}m.tif`，对研究区边界求交后矢量化，交付 `files/lulc_{year}_{resolution_m}m.zip`。ZIP 包含 `.shp/.shx/.dbf/.prj/.cpg`，要素字段为 `class_id,class_name,year,area_km2`，面积用投影平方米换算，分类图使用 1 至 4 编码。
- [ ] 生成 `files/lulc_{year}_{resolution_m}m.png` 地图覆盖图，最近邻投影到 `EPSG:3857`，无效域透明。双期 30 m 显示范围、图像宽高和色表一致。用同批次 2021 年 30 m 结果制作 `files/fig02_ablation.png`，在大丰毗河沿岸、新繁林盘两个可比窗口各展示 SVM、RF 和最终图，每个窗口的三图用同一范围和分辨率。图件使用实际结果和精度数据。该对照衡量三条完整路线的表现，单独衡量 CRF 贡献需要额外的同模型对照。
- [ ] 聚合所有已核验的 `evaluation.json`，写 `{run_id,data}` 形式的 `accuracy.json`，按 `year,resolution_m,model_id` 区分。归档训练和后处理参数，向发布负责人交付 `classification-index.json`，根字段为 `run_id,layers,files,figures,steps`。各数组元素分别复用接口草案的 `layers.layers[]`、`artifacts.files[]`、`artifacts.figures[]` 与 `provenance.steps[]` 类型，供项目负责人合并。未签认分类图的图层项按实况填写 `not_available`。若有真实但未达门槛的精度报告，按实值交付给评价负责人，可独立展示质量状态。
- [ ] 执行 `python -m pytest tests/optimized_classification/test_export.py -q`，预期颜色与四类图例一致，出图和精度 JSON 使用同批次，15 m 缺席时资源状态准确。核对压缩包成员、下载 MIME、真实空间范围、空值序列化与 `OA` 严格门槛显示。

### C10 阶段命令和测试闭环

- [ ] 复用 `load_context()` 解析配置与环境；`main()` 调用对应工作包。`freeze-split` 与 `export` 为批次级命令，`prepare`、`classify`、`evaluate` 需要 `--year` 和 `--resolution`。`classify` 在 30 m 执行 C05 及 C04→C06→C07，在 15 m 执行 C04→C06→C07。输出运行标识、阶段、产物路径或明确的缺输入项。
- [ ] 执行 `python -m pytest tests/optimized_classification/test_pipeline.py -q`，检查三个网格的完整文件链、两个 30 m 对照各三条评价记录，以及 15 m 只有优化分类评价。对固定夹具二次执行到不同运行目录，核对分组、类图和矩阵。再执行 `python -m pytest tests/unit/test_classify.py tests/unit/test_samples.py tests/unit/test_evaluate.py -q` 验证首版关联行为。

### C11 真实批次与签认

- [ ] 确认匹配的两期地表反射率及有效掩膜、正式研究区边界、上游 22 维输入、RRN 与 1992 CLCD、训练及独立标签版本。15 m 的输入另附波段来源和真实空间分辨率说明。核验 CLCD 年份、分类表与源产品元数据。参见 [CLCD 数据集](https://zenodo.org/records/5210928)。工作区仍缺输入的项目记录 `blocked_missing_input`。
- [ ] 由运行负责人执行第 5 节的正式命令，记录实际配置、依赖版本、执行状态和产物校验摘要。冻结地图后，由独立评价人员读取留出标签、出具逐类与总体指标，按 G3 签认。
- [ ] 交付 `run-manifest.json`，包含 `run_id,code_revision,method_revision,sample_version,split_id,inputs,commands,artifacts,checks`。命令含开始/结束时间、退出码、日志路径；成果含相对路径、大小、SHA-256。结果逐网格记 `passed`、`below_minimum`、`incomplete_evaluation` 或 `blocked_missing_input`；依赖和资源问题另记 `blocked_environment`。目标 `0.88` 独立登记。

## 5 实景执行顺序与并发安排

开发依赖见第 3 节，以下是数据就绪后真正的运行依赖。C11 协调同一个批次，冻结方法和数据版本。各命令使用独立进程。临时文件放在 `$RS_SCRATCH_ROOT/optimized_classification/{run_id}/{year}/{resolution_m}m/`，避免不同网格写同一个临时文件。

| 运行顺序 | 可同时进行的操作 | 何时可以交给下一环节 |
| --- | --- | --- |
| ① 冻结组划分 | 在两个年份的 ROI 完成组号复核时，预处理组可继续产出 22 波段和 15 m 输入 | 同批次只生成一次 `split.json`，之后固定版本 |
| ② 准备网格输入与样本 | 2021 年 30 m 和 15 m 的 `prepare` 可以独立运行；1992 年 `prepare` 等两期 RRN、CLCD 与 2021 年训练 ROI 齐备 | 每个网格写出自己的 `train_pixels.csv`、留出掩膜和采样报告；1992 不必等 2021 年模型 |
| ③ 分类推理 | 三个网格各自 `classify`。同一 30 m 网格内，SVM/RF 像元对照与 SLIC→Stacking→DenseCRF 两条链彼此独立 | 固定的模型、参数和分类栅格交给独立评价人。两条 30 m 链使用同一特征掩膜 |
| ④ 评价 | 每个网格产物齐备后可单独 `evaluate`，不同网格的评价可同时运行 | 同年 30 m 三模型交齐后给出完整对照；每个网格记录门槛与证据状态 |
| ⑤ 汇总发布 | 评价人员核对报告时，制图人员可准备相同范围的专题排版 | C11 完成 G3 签认后，C09 读取获准网格一次性汇总。下游变化分析等两期 30 m 都通过 |

阶段 CLI 在项目根目录运行。以下 PowerShell 片段是未来操作示例。`$classificationArgs` 在每个独立终端使用相同配置、环境文件及批次号。正式运行和单元验证使用 F 盘解释器、缓存和临时目录。若使用 pytest，运行前把 `TEMP` 与 `TMP` 指向已准备的 F 盘临时目录。

```powershell
$env:PYTHONPATH = (Resolve-Path .\src).Path
$classificationArgs = @(
    '--config', 'configs/optimized_classification.toml',
    '--env-file', '.env',
    '--run-id', 'xindu-classification-20261110-r01'
)

# 样本负责人在批次开始时执行一次
python -m rs_urban.optimized_classification @classificationArgs --stage freeze-split

# 下列三对参数由对应网格的负责人分别使用，可分终端运行
# 1992 30、2021 30、2021 15。以下以 2021 30 为例
python -m rs_urban.optimized_classification @classificationArgs --stage prepare --year 2021 --resolution 30
python -m rs_urban.optimized_classification @classificationArgs --stage classify --year 2021 --resolution 30

# 由独立评价人员在地图冻结后运行
python -m rs_urban.optimized_classification @classificationArgs --stage evaluate --year 2021 --resolution 30

# 签认结果写入 run-manifest.json 后，由成果负责人执行一次
python -m rs_urban.optimized_classification @classificationArgs --stage export
```

命令完成正常阶段输出时返回 `0`。数据或执行错误返回非零并记录具体阶段和输入。`evaluate` 正常计算但 OA 未达标，仍写入实测评价并正常退出，是否通过由 G3 判断。`export` 从 `run-manifest.json` 的 `checks` 读取已签认网格，将它们作为 `approved_keys` 传给 C09。每个网格的 `checks` 至少含 `year,resolution_m,status,evidence_path`，`evidence_path` 为报告根目录相对路径。发布完成后补录产物证据。

## 6 验收与发布门槛

| 门槛 | 审核材料 | 判定方式 |
| --- | --- | --- |
| G0 契约冻结 | 四类判读表、上游特征清单、参数配置、环境探针和文件归属表 | 三个网格、类码、波段顺序、数据源及留出协议能被所有工作包引用 |
| G1 工作包验证 | 每包 `pytest` 实测结果、样例产物或预期阻塞证据 | 核对本包验收断言。修改公共字段时由 C00 更新契约后重新验证受影响工作包 |
| G2 集成通过 | 三个网格的测试运行记录、两次结果比对和首版分类关联测试 | 证明阶段文件可以接续、输出编码和掩膜正确。真实输入与运行环境齐备后，才转入实景 |
| G3 实景科学验收 | 锁定模型、最终分类图、空间组清单、独立混淆矩阵、OA、Kappa、逐类指标 | 每个网格分别签认。独立留出四类齐全且每类至少两组，最终分类 OA 严格大于 0.75 才通过最低门槛。OA 严格大于 0.88 才记录达到优化目标。记录边界样区错分和各类支持数 |
| G4 接口及下游交付 | 分类 GeoTIFF、SHP ZIP、地图 PNG、`accuracy.json`、索引、批次报告 | 三图的图层 ID 固定为 `lulc_1992_30m`、`lulc_2021_30m`、`lulc_2021_15m`。文件、图例、精度和来源都对上 `run_id`。下游分析另外核对两期 30 m 网格一致及共同有效掩膜可求交 |

2021 年 15 m 走单独验收。同一版本若只完成 30 m，可交付已签认的 30 m 结果，并将 15 m 标记不可用。完整分类交付包含三个通过最低门槛的最终图、两期各三条可比评价记录及各自的文件清单。低于门槛的评价可供诊断，继续调整时使用训练内验证。独立留出启封后若需重新作正式验收，须另行冻结未参与调参的独立样本版本。

### 班组交接记录

每个包合并前写清工作包编号、负责人、复核人、输入版本、输出相对路径、验证命令及结果、未解决项及其负责方。C00 变更公共字段时同步列出受影响包。真实批次中由 C11 统一汇总 `run-manifest.json`，分类、评价和发布各保留自身的实测记录。真实影像、ROI、训练产物、模型、地图及临时文件按仓库约定留在 Git 之外。

### 项目文档依据

- 团队执行方案第三、四和六节提供 22 维特征、CVA、SLIC、Stacking、后处理和消融图目标。本文将附件示例代码与文字方案之间的差异落实到工作包契约。
- 首版的目录、网格与复用范围见 [首版公共数据与接口契约](../../03-contracts.md) 和 [首版并发开发计划](2026-10-14-first-release-parallel-plan.md)。
- 地图和精度发布字段以 [优化版后端接口草案](../../08-backend-api.md) 为交接依据。
