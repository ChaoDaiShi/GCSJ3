# 新都区遥感分类与城市扩张后端接口文档

**接口版本 `1.0.0` · 联调草案 · 2026-11-08**

本文约定前端如何读取成都市新都区 1992–2021 年遥感分类和城市扩张成果。前端从发布清单进入，按同一批次读取地图、统计、精度和专题数据。下文的 `GET` 路径可以由离线导出的静态文件提供，适用于本地联调。遥感计算仍由离线流水线完成。

**当前交付是接口约定。** 仓库已有首版 Python/CLI 与 QGIS 工程脚本，首版采用五类地物、十维特征和随机森林，2021 年 15 m 融合图用于展示。团队执行方案提出的四类地物、OBIA-Stacking、多分辨率分类和多维分析属于独立成果口径，本文为它定义 `xindu_optimized_4class` 发布类型。当前仓库未提供该类型的正式成果包或 HTTP 服务。首版五类栅格及其精度数据不能挂到此类型下。真实数据与样本齐备后，由离线侧验证并发布对应成果。

## 1 快速接入

1. 将 API 基地址配置为同源 `/api/v1/`，开发时可指向本地 Mock 目录。读取 `manifest.json`，检查 `contract_version`、`profile`、`release_state` 和 `data_origin`。
2. `not_published` 时展示「暂无已发布成果」。`published` 时固定当前 `run_id`，只读取清单中状态为 `ready` 的资源。Mock 批次须在界面明显标注「联调示例」。
3. 地图先读 `layers.json`，按其返回的图例和资源路径加载；街镇图形与统计用 `unit_id` 关联。分类图、变化图、专题图各用自己的图例。
4. 专题图表只读同批次的对应数据。切换批次时重新加载资源。面积、比例、排名及精度是否达标采用离线结果，浏览器负责筛选和格式化显示。

### 请求与响应规则

| 项目 | 约定 |
| --- | --- |
| 方法与参数 | 所有资源使用 `GET`，无请求体、查询参数、分页和登录步骤；`run_id`、`layer_id`、`filename` 是路径参数。页面筛选在已下载的数组内完成 |
| 路径 | `Base URL` 以 `/api/v1/` 结尾。接口表及 JSON 的 `path` 均相对此基地址解析，即使引用出现在子目录文件中也一样。资源使用清单或索引返回的路径 |
| 响应 | `.json` 使用 UTF-8 `application/json`；`.geojson` 使用 `application/geo+json`；二进制类型见第 9 节 |
| 状态码 | `200` 表示文件可读；`404` 表示路径或文件不存在；`405` 表示宿主拒绝该方法；`5xx` 和网络错误表示读取失败。静态宿主的错误响应体没有固定 JSON 结构。前端以状态码分支 |
| 业务状态 | 未发布和不可用由清单的 `release_state`、`status`、`reason` 表示。`ready` 文件返回 404 时显示「成果文件缺失」，区分于「尚未发布」 |
| 版本 | `v1` 固定路径和字段含义，次版本允许增加字段。`run_id` 为单段字符串，只含 ASCII 字母、数字、`-`、`_`，对应一个不可变成果批次。更新成果时发布新批次并更新入口清单 |
| 字段 | 表中字段均存在，`T?` 表示该字段可取 `null`，`T[]` 表示数组。JSON 数值使用有限数字，标识符使用字符串。`null` 表示缺测或不适用，`[]` 表示对应结果已发布且无记录，`0` 表示观测值为零 |

除入口清单外，所有 `.json` 资源共用 `{ "run_id": string, "data": T }`；各节样例默认展示 `data`。GeoJSON 根对象为原生 `FeatureCollection`。文件路径中的 `run_id` 与入口一致。文中 JSON 均为联调示例，日期、编码和数值示例不作为研究结论。

### 路由总表

| 方法 | 相对路径 | 清单键 | 前端用途 |
| --- | --- | --- | --- |
| GET | `manifest.json` | 入口 | 批次状态、研究范围、资源导航 |
| GET | `runs/{run_id}/provenance.json` | `provenance` | 数据来源、影像日期、网格和处理流程 |
| GET | `runs/{run_id}/layers.json` | `layers` | 地图图层、图例、显示范围 |
| GET | `runs/{run_id}/layers/{layer_id}.geojson` | 由图层索引发现 | 区界、街镇、LEI 斑块、重心等空间要素 |
| GET | `runs/{run_id}/expansion.json` | `expansion` | 区级与九街镇面积、变化、速度、K、UEII |
| GET | `runs/{run_id}/accuracy.json` | `accuracy` | 两期精度、混淆矩阵、三模型对照 |
| GET | `runs/{run_id}/transitions.json` | `transitions` | 四类转移矩阵、桑基图 |
| GET | `runs/{run_id}/lei.json` | `lei` | 三种扩张模式、面积及斑块统计 |
| GET | `runs/{run_id}/terrain.json` | `terrain` | 地形梯度、DEM 及重心和椭圆信息 |
| GET | `runs/{run_id}/flood.json` | `flood` | 水系缓冲区与 TWI 敏感区暴露 |
| GET | `runs/{run_id}/landscape.json` | `landscape` | 耕地转出、农田参考范围、斑块密度和最大斑块指数 |
| GET | `runs/{run_id}/policies.json` | `policies` | 政策时间轴、空间叠加结果 |
| GET | `runs/{run_id}/drivers.json` | `drivers` | 地理探测器因子、交互结果 |
| GET | `runs/{run_id}/artifacts.json` | `artifacts` | 六组专题图、三张主表及数据下载 |
| GET | `runs/{run_id}/files/{filename}` | 由成果索引发现 | 下载实际文件或加载地图 PNG/DEM |

## 2 发布清单与数据来源

### 2.1 发布清单 `manifest.json`

| 字段 | 类型 | 含义 |
| --- | --- | --- |
| `contract_version` | string | `1.0.0` |
| `profile` | string | `xindu_optimized_4class` |
| `project_id`, `project_name` | string | 固定标识 `xindu_urban_expansion`、展示名 `成都市新都区遥感分类与城市扩张` |
| `years`, `boundary_year`, `expected_township_count` | `[1992,2021]`, integer, integer | 两个观测年份、统一边界年份 `2021`、街镇数 `9` |
| `release_state` | enum | `not_published` 或 `published` |
| `run_id`, `published_at`, `data_origin` | string? | 已发布时分别为批次标识、带时区的 ISO 8601 时间、`observed`（真实业务数据）或 `mock`（联调）；未发布时均为 `null` |
| `resources` | object | 已发布时包含路由总表的 12 个清单键，值为下述 `ResourceRef`；未发布时为 `{}` |

`ResourceRef` 为 `{status, path, reason}`。`ready` 时 `path` 是字符串、`reason` 为 `null`；`not_available` 时 `path` 为 `null`、`reason` 为 `missing_input`（缺输入）、`not_computed`（未计算）或 `not_verified`（产物待核验）。图层项和专题图项也使用此结构。一个发布批次可包含已核验的部分资源，是否达到精度阈值由评价接口单独表达。真实批次须有 `provenance`、`layers`、`artifacts` 三项可读，且批次中至少有一项分类或分析成果。

```json
{
  "contract_version": "1.0.0",
  "profile": "xindu_optimized_4class",
  "project_id": "xindu_urban_expansion",
  "project_name": "成都市新都区遥感分类与城市扩张",
  "years": [1992, 2021],
  "boundary_year": 2021,
  "expected_township_count": 9,
  "release_state": "not_published",
  "run_id": null,
  "published_at": null,
  "data_origin": null,
  "resources": {}
}
```

### 2.2 数据来源 `provenance.json`

| 字段 | 类型及含义 |
| --- | --- |
| `code_revision`, `method_revision` | string，离线源码版本与方法配置版本，指向该批次实际采用的设置 |
| `scenes` | `{year, requested_date, acquisition_date, sensor, product_id, processing_level, radiometry, source_id}[]`。`year` 为 integer，`requested_date` 为 string，其余为 string?；日期格式 `YYYY-MM-DD`，实际日期按元数据填报。每年一条，缺已核验场景时实际场景字段为 `null` |
| `sources` | `{source_id, title, provider, reference_year, source_url, use}[]`。`reference_year` 为 integer?，`source_url` 为 string?，其余为 string。登记影像、边界、样本、DEM、水系、耕地、政策、道路等实际来源 |
| `steps` | `{step_id, method, status, parameters, source_ids, artifact_ids}[]`。前两项为 string，`status` 为 `complete` 或 `not_run`，`parameters` 为 JSON object，末两项为 string[]。只记录该批次实际参与或列入但未执行的步骤 |
| `grids` | `{grid_id, crs, resolution_m, bounds, width, height, geotransform}[]`。前两项为 string，尺寸和分辨率为 integer，`bounds` 为四个投影坐标，`geotransform` 为六个 GDAL 顺序的数字 |
| `boundary_source_id`, `district_unit_id` | string，边界来源及区级真实编码 |

`requested_date` 分别为 `1992-08-16`、`2021-02-05`。科学计算用 `EPSG:32648`，跨期用对齐的 `grid_30m` 和共同有效掩膜，年份显示可使用 2021 年 `grid_15m`；若两网格均发布，外包框一致。`bounds=[xmin,ymin,xmax,ymax]`，`geotransform=[xmin,xres,0,ymax,0,-yres]`。GeoTIFF 原生投影、分辨率和空值另随成果说明。分类栅格中 `0` 为 NoData。

`steps` 的关键标识包括 `surface_reflectance`、`pansharpen`、`rrn`、`feature_stack`、`sample_transfer`、`segmentation`、`classification`、`postprocess`、`independent_validation`。`feature_stack.parameters` 给出 `feature_count: integer` 和按栅格波段顺序的 `feature_names: string[]`，二者长度一致。`postprocess.method` 写实际方法，例如 `densecrf`。附件叙述与示例代码的特征数、SLIC 概率聚合和后处理不同，图例和方法说明以该批次可核验的记录为准。

## 3 地图与图例

### 3.1 图层索引 `layers.json`

`data` 为 `{class_legend, change_legend, layers}`。两个图例为 `{code: integer, label: string, color: string}[]`，`color` 为 `#RRGGBB`。下表为接口草案的默认配色，实际前端读取索引返回值。两套图例各自使用自己的编码空间。

| 编码 | 四类地物 `class_legend` | 色值 | 建设变化 `change_legend` | 色值 |
| --- | --- | --- | --- | --- |
| 1 | 城镇及建设用地 | `#D95F02` | 持续建设 | `#D95F02` |
| 2 | 耕地 | `#E6C84F` | 新增建设 | `#E41A1C` |
| 3 | 林草植被 | `#2E8B57` | 减少建设 | `#377EB8` |
| 4 | 水体 | `#377EB8` | 持续非建设 | `#B3B3B3` |

`layers` 为图层对象数组。每个对象含 `layer_id: string`、`title: string`、`kind: "geojson" | "image"`、`year: integer?`、`resolution_m: integer?`、`legend_id: "class" | "change" | null`、`ref: ResourceRef`、`bounds_lonlat: number[4]?`、`image_bounds_3857: number[4]?`。年份或栅格分辨率不适用时取 `null`。`bounds_lonlat=[west,south,east,north]`，有要素或有影像时提供。只有已发布 `image` 才有 `image_bounds_3857=[min_x,min_y,max_x,max_y]`，单位米。

| `layer_id` | 类型 | 年份与用途 |
| --- | --- | --- |
| `study_area`, `townships` | geojson | 2021 区界、九街镇统计边界 |
| `false_color_1992_30m`, `false_color_2021_30m`, `pan_rgb_2021_15m` | image | 双期假彩色、2021 全色融合图 |
| `lulc_1992_30m`, `lulc_2021_30m`, `lulc_2021_15m` | image | 四类最终分类，`legend_id=class` |
| `urban_change_30m` | image | 共同有效网格上的建设变化，`year=null`，`legend_id=change` |
| `lei_patches`, `built_centroids`, `built_ellipses` | geojson | 新增建设斑块、两个重心、两个标准差椭圆 |
| `waterways`, `river_buffers`, `twi_sensitive` | geojson | 水系、统计缓冲区、TWI 敏感区 |
| `terrain_zones`, `farmland_reference`, `policy_zones` | geojson | 地形分带、农田参考、政策功能区 |

图层表中各 ID 在索引中各出现一次，暂缺的图层用 `ref.status=not_available`。已发布 GeoJSON 的路径为 `runs/{run_id}/layers/{layer_id}.geojson`。地图 PNG 在离线侧投影到 `EPSG:3857`，无效区域透明，分类与变化图重投影用最近邻。双期 30 m 分类图使用相同显示边界、图像宽高和色表，`0` 不进入图例。可下载的 GeoTIFF 保留科学计算投影。三维地形从第 7.1 节的 DEM 成果读取高程值。

### 3.2 GeoJSON 要素属性

所有要素有字符串 `Feature.id`，在其图层内唯一。GeoJSON 使用 WGS 84 十进制度，坐标顺序 `[经度,纬度]`。输出不带自定义 `crs`；面积、距离和缓冲在投影坐标中由离线侧计算。规范见 [RFC 7946](https://www.rfc-editor.org/rfc/rfc7946.html#section-4)。

| 图层 | geometry.type | properties 必备字段 |
| --- | --- | --- |
| `study_area`, `townships` | Polygon 或 MultiPolygon | `unit_id: string`、`name: string`、`unit_type` 取 `district`、`street` 或 `town`、`boundary_year: 2021` |
| `lei_patches` | Polygon 或 MultiPolygon | `patch_id: string`、`area_km2: number`、`old_built_ring_km2: number`、`other_ring_km2: number`、`lei_pct: number?`、`mode: LeiMode`，定义见第 6.2 节 |
| `built_centroids` | Point | `year` 取 `1992` 或 `2021` |
| `built_ellipses` | Polygon 或 MultiPolygon | `year` 取 `1992` 或 `2021`，`major_sd_m: number`、`minor_sd_m: number`、`azimuth_deg: number?`，定义见第 7.1 节 |
| `waterways` | LineString 或 MultiLineString | `waterway_id: string`、`name: string?` |
| `river_buffers` | Polygon 或 MultiPolygon | `buffer_m` 取 `200` 或 `500`，每个距离一个融合后的区内面要素 |
| `twi_sensitive` | Polygon 或 MultiPolygon | `threshold: number`，与洪涝接口 `twi_threshold` 一致 |
| `terrain_zones` | Polygon 或 MultiPolygon | `zone_id: TerrainZoneId`，定义见第 7.1 节 |
| `farmland_reference` | Polygon 或 MultiPolygon | `source_id: string`、`reference_type` 取 `official_basic_farmland` 或 `cropland_proxy`、`reference_year: integer?` |
| `policy_zones` | Polygon 或 MultiPolygon | `zone_id: string`、`name: string`、`event_ids: string[]` |

`study_area` 只有 1 个区级面，`townships` 有 9 个街镇面。统一口径涉及大丰、三河、石板滩、新都、桂湖、斑竹园、新繁 7 个街道及清流、军屯 2 个镇。行政编码按经核验的边界来源发布，保留前导零。地图点击及表格联动使用 `unit_id`，区级行与街镇行分别展示。

重心图层响应示例，点位仅用于演示坐标格式。

```json
{
  "type": "FeatureCollection",
  "features": [
    {"type":"Feature","id":"1992","geometry":{"type":"Point","coordinates":[104.15,30.82]},"properties":{"year":1992}},
    {"type":"Feature","id":"2021","geometry":{"type":"Point","coordinates":[104.16,30.81]},"properties":{"year":2021}}
  ]
}
```

## 4 街镇扩张与区级汇总

`GET runs/{run_id}/expansion.json` 的 `data` 为 `{elapsed_years: 29, district: ExpansionRow, townships: ExpansionRow[]}`。街镇数组包含 9 行，按 `unit_id` 升序；排名可按 `annual_intensity_pct` 从高到低在前端排序，空值置后。区级行独立。

| `ExpansionRow` 字段 | 类型 | 定义 |
| --- | --- | --- |
| `unit_id`, `name`, `unit_type`, `boundary_year` | string, string, enum, integer | 与边界图层一致 |
| `total_area_km2`, `comparable_area_km2`, `valid_ratio` | number | 辖区面积、共同有效面积、两者之比 `comparable / total` |
| `persistent_km2`, `added_km2`, `lost_km2`, `persistent_nonbuilt_km2` | number? | 按变化图例顺序，四项之和为共同有效面积 |
| `built_1992_km2`, `built_2021_km2` | number? | 分别为 `persistent + lost` 与 `persistent + added`，两期均只算共同有效范围 |
| `net_km2`, `annual_net_km2` | number? | `added − lost`、`net / 29`，可为负，单位分别为 km²、km²/年 |
| `annual_dynamic_pct` | number? | 年均动态度 K，`net / built_1992 / 29 × 100`；1992 年建设面积为 0 时取 `null` |
| `annual_intensity_pct` | number? | 年均扩展强度 UEII，`net / total / 29 × 100`，分母是辖区总面积 |

共同有效面积为 0 时保留街镇行，`comparable_area_km2=0`、`valid_ratio=0`，可空指标均为 `null`。总面积与变化面积均采用边界求交后的投影面积，不能用 GeoJSON 显示几何反算。`valid_ratio=0.85` 显示为 `85%`；`annual_intensity_pct=0.85` 显示为 `0.85%/年`。

下面是一行 `ExpansionRow` 的示例。

```json
{
  "unit_id": "MOCK-01", "name": "联调街道", "unit_type": "street", "boundary_year": 2021,
  "total_area_km2": 40, "comparable_area_km2": 36, "valid_ratio": 0.9,
  "persistent_km2": 4, "added_km2": 8, "lost_km2": 1, "persistent_nonbuilt_km2": 23,
  "built_1992_km2": 5, "built_2021_km2": 12, "net_km2": 7,
  "annual_net_km2": 0.2413793103448276,
  "annual_dynamic_pct": 4.827586206896552,
  "annual_intensity_pct": 0.603448275862069
}
```

## 5 分类精度与消融对比

`GET runs/{run_id}/accuracy.json` 返回下列字段。消融实验使用每年同一份独立留出集和 30 m 网格。最终图如果另有 15 m 独立评价，须另列结果，并标注评价网格及留出集，前端不将其并入 30 m 排名。

| 字段 | 类型 | 含义 |
| --- | --- | --- |
| `class_order` | `[1,2,3,4]` | 固定行列顺序，行是真值，列是预测 |
| `minimum_oa_exclusive`, `target_oa_exclusive` | number | 最低验收 `0.75` 与优化目标 `0.88`，均按未舍入 OA 严格大于比较 |
| `evaluations` | `Evaluation[]` | 评价记录。键为 `(year, model_id, resolution_m)`，同键一条 |

`Evaluation` 包含以下字段。

| 字段 | 类型 | 含义 |
| --- | --- | --- |
| `year`, `resolution_m`, `model_id` | integer, integer, enum | 模型 ID 为 `svm_6band`、`rf_indices`、`obia_stacking`。末项评的是该批次最终图。分辨率为 30 m 或 15 m，15 m 仅用于 2021 年的 `obia_stacking` |
| `holdout_id`, `sample_count`, `group_count` | string, integer, integer | 独立留出集标识、样本数、空间组数。CVA 迁移样本用于训练，独立评价需单独核验 |
| `oa`, `kappa` | number, number? | OA 为 `[0,1]`，Kappa 为 `[-1,1]`，公式分母为 0 时 Kappa 取 `null` |
| `confusion_matrix` | integer[4][4] | 非负整数，总和等于 `sample_count` |
| `class_metrics` | `{class_id, precision, recall, f1, support}[]` | 按分类顺序，后三种精度指标为 `number?` 比例，`support` 为真实样本数，等于对应行和 |
| `meets_minimum`, `meets_target` | boolean? | 只对 `obia_stacking` 返回判定；任一类没有独立留出样本时两者为 `null`，页面显示「评价不完整」 |

某类有真值但没有预测时 `precision` 和 `f1` 记 0；没有真值时该类 `recall` 与 `f1` 为 `null`，未定义的 `precision` 也为 `null`。OA 为对角线之和除以样本总数。三个模型的同年同网格对比依赖相同 `holdout_id`，缺少模型或留出集不同则不显示为完整消融对比。方案中的精度百分比和预期增幅不作为返回值。

```json
{
  "class_order": [1, 2, 3, 4],
  "minimum_oa_exclusive": 0.75,
  "target_oa_exclusive": 0.88,
  "evaluations": [
    {
      "year": 2021, "resolution_m": 30, "model_id": "obia_stacking",
      "holdout_id": "mock-holdout-2021", "sample_count": 40, "group_count": 12,
      "oa": 0.9, "kappa": 0.8666666666666667,
      "confusion_matrix": [[9, 1, 0, 0], [1, 9, 0, 0], [0, 0, 9, 1], [0, 0, 1, 9]],
      "class_metrics": [
        {"class_id": 1, "precision": 0.9, "recall": 0.9, "f1": 0.9, "support": 10},
        {"class_id": 2, "precision": 0.9, "recall": 0.9, "f1": 0.9, "support": 10},
        {"class_id": 3, "precision": 0.9, "recall": 0.9, "f1": 0.9, "support": 10},
        {"class_id": 4, "precision": 0.9, "recall": 0.9, "f1": 0.9, "support": 10}
      ],
      "meets_minimum": true, "meets_target": true
    }
  ]
}
```

## 6 土地转移与扩张模式

### 6.1 土地转移 `transitions.json`

`data` 为 `{from_year: 1992, to_year: 2021, class_order: [1,2,3,4], rows: TransitionRow[]}`。`rows` 含区级与 9 个街镇，依 `unit_id` 关联边界。每行提供 `unit_id: string`、`comparable_area_km2: number`、`matrix_km2: number[4][4]?`。矩阵行对应 1992 年，列对应 2021 年，单元值是共同有效面积内的非负转移面积，包含对角线上未变化地类。矩阵总和等于 `comparable_area_km2`，无共同观测时矩阵为 `null`。

桑基节点用年份和类别编码拼接，例如 `1992-2` 与 `2021-1`。从非零矩阵单元生成有向连线，面积作为 `value`。耕地转建设为矩阵第 2 行第 1 列；1992 年水田占用需要单独地类数据支持，四分类数据只能显示「耕地转建设」。

下面的区级 `TransitionRow` 示例总面积为 36 km²，新增建设为第 1 列除去对角线的 8 km²，减少建设为第 1 行除去对角线的 1 km²。

```json
{
  "unit_id": "MOCK-DISTRICT",
  "comparable_area_km2": 36,
  "matrix_km2": [[4, 1, 0, 0], [6, 10, 1, 0], [2, 1, 7, 0], [0, 0, 0, 4]]
}
```

### 6.2 景观扩张指数 `lei.json`

以共同有效 30 m 网格上的新增建设提取斑块。草案按 8 邻接识别连通斑块，使用 100 m 外环（从缓冲面扣除斑块自身），再与研究区和共同有效范围相交。`A_o` 为环内 1992 年建设面积，`A_v` 为环内其余可比面积。整块判型后与街镇边界求交汇总，跨街镇斑块的区级数量按 `patch_id` 去重。

| `LeiMode` | 显示名 | 判定 |
| --- | --- | --- |
| `infilling` | 填充式 | `LEI > 50` |
| `edge` | 边缘蔓延式 | `0 < LEI ≤ 50` |
| `outlying` | 飞地式 | `LEI = 0` |
| `unclassified` | 无法判型 | `A_o + A_v = 0`，`lei_pct=null` |

`LEI = A_o / (A_o + A_v) × 100`。`lei_patches` 地图要素提供 `A_o=old_built_ring_km2`、`A_v=other_ring_km2` 和 `lei_pct`。统计对象定义如下。

| `data` 字段 | 类型及含义 |
| --- | --- |
| `buffer_m`, `connectivity`, `patch_layer_id` | 固定 `100`、`8`、`lei_patches` |
| `summaries` | `{unit_id, mode, patch_count, area_km2, share_pct}[]`。每个区或街镇固定四行，依上表顺序。`patch_count` 为 integer?，`area_km2`、`share_pct` 为 number?。有共同观测时，`patch_count` 统计与本区有正面积交集的斑块；`share_pct = mode_area / total_added_area × 100`，没有新增建设时比例为 `null` |

区级 `area_km2` 应与各街镇同模式面积之和一致；`patch_count` 可能因跨界而重复。无共同有效观测时三项数值均为 `null`。

```json
{
  "unit_id": "MOCK-01", "mode": "edge",
  "patch_count": 3, "area_km2": 4, "share_pct": 50
}
```

## 7 地形 洪涝 耕地和政策

### 7.1 地形梯度与重心 `terrain.json`

| `data` 字段 | 类型及含义 |
| --- | --- |
| `dem_artifact_id` | string?，指向 `artifacts.files` 中的 DEM GeoTIFF 文件 ID；未发布 DEM 时为 `null` |
| `vertical_exaggeration`, `ellipse_sigma` | number，三维图默认垂直放大 `3` 倍，标准差椭圆取 `1` 倍 |
| `zone_stats` | `{unit_id, zone_id, added_km2, share_pct}[]`；每个区或街镇固定五行，面积与占该单元全部新增建设的百分比为 number? |
| `centroids` | `{year, coordinates, major_sd_m, minor_sd_m, azimuth_deg}[]`。两期各一条。`coordinates` 为 `[lon,lat]?`，其余三个量为 number?，长度为米，角度由正北顺时针，椭圆主轴角范围 `[0,180)` |
| `displacement_m`, `bearing_deg` | number?，两期重心位移距离与由 1992 指向 2021 的方位角，方位角范围 `[0,360)`。任一期无重心时两者均为 `null`；重合时方向为 `null` |

区级重心和椭圆按共同有效范围内的建设面积加权，计算使用投影坐标；地图位置由同批次 `built_centroids` 与 `built_ellipses` 图层给出。有重心但椭圆无法计算时，轴长与角度为 `null`，对应年份不发布椭圆要素。源 DEM 单波段 GeoTIFF 记录 NoData 和原始分辨率，像元值以米计。垂直夸张只应用在三维展示。

地形分带用坡度与高程同时命中。阈值边界及覆盖余量采用下表，分带面积含未分带、缺地形两项，便于核对全量新增建设。

| `TerrainZoneId` | 地形带 | 坡度与高程 |
| --- | --- | --- |
| `plain` | 冲积平坝 | `[0,2)`° 且 `[450,505)` m |
| `terrace` | 缓台地 | `[2,5)`° 且 `[505,530)` m |
| `low_hill` | 低丘缓坡 | `[5,15]`° 且 `[530,602]` m |
| `other` | 其他地形 | 两项地形值均有效但未命中前三带 |
| `unknown` | 地形缺测 | 高程或坡度缺测 |

有共同观测而无新增建设时，各分带面积为 `0`、占比为 `null`；无共同观测时两项均为 `null`。两个观测年份只支持全期变化与空间对照，阶段性变化需对应的中间期影像证据。

### 7.2 水系缓冲区与 TWI 敏感区 `flood.json`

| `data` 字段 | 类型及含义 |
| --- | --- |
| `buffer_distances_m`, `waterway_source_id` | `[200,500]`、string，水系缓冲距离和来源 |
| `twi_threshold`, `twi_threshold_method` | number?、string?，敏感区阈值和确定方法；未产出 TWI 分区时均为 `null`，只返回缓冲区数据 |
| `rows` | `FloodRow[]`，按 `unit_id`、`buffer_m`、`zone_type` 区分区级与街镇结果 |

`FloodRow` 包含 `unit_id: string`、`buffer_m: 200 或 500`、`zone_type: "buffer" 或 "buffer_twi"`、`comparable_area_ha: number`、`built_1992_ha`、`built_2021_ha`、`added_ha`、`built_share_1992_pct`、`built_share_2021_pct`、`share_change_pp`（后六项均为 `number?`）。`buffer_twi` 是水系缓冲与高 TWI 敏感区的交集；未产出 TWI 分区时不生成此类行。每个适用的单元、距离和分区类型一行。相同距离的重叠河段先融合，200 m 与 500 m 为各自完整范围，面积不能相加。

分母是分区内的共同有效面积。各年 `built_share_*_pct = built_*_ha / comparable_area_ha × 100`，`share_change_pp` 是两期占比之差，单位百分点。无共同有效面积时后六项为 `null`。建设用地占比是硬化暴露的代理指标，页面标注「建设用地暴露」，仅用于表达地形与水系敏感性。附件图件及示例脚本另用了 300 m；本草案采用正文的 200 m、500 m 统计口径，专题图标签须与所选距离一致。

```json
{
  "unit_id": "MOCK-01", "buffer_m": 200, "zone_type": "buffer",
  "comparable_area_ha": 100, "built_1992_ha": 20, "built_2021_ha": 45, "added_ha": 30,
  "built_share_1992_pct": 20, "built_share_2021_pct": 45, "share_change_pp": 25
}
```

### 7.3 耕地转出与景观格局 `landscape.json`

| `data` 字段 | 类型及含义 |
| --- | --- |
| `farmland_reference` | `{source_id, reference_type, reference_year} 或 null`。类型和值与第 3.2 节的同名图层一致。`cropland_proxy` 显示为「耕地参考范围」，官方基本农田边界才使用 `official_basic_farmland` |
| `connectivity` | `8`，同类斑块连通规则 |
| `conversion` | `{unit_id, cropland_to_built_km2, share_of_added_pct, added_in_farmland_reference_km2}[]`。后三项均为 number?，最后一项按空间叠加计算，缺农田参考范围或缺共同观测时取 `null` |
| `patterns` | `{unit_id, year, class_id, patch_count, patch_density_per_km2, largest_patch_index_pct}[]`。每区或街镇、每年、每地类各一条；后三项分别为 integer?、number?、number? |

`cropland_to_built_km2` 来自 `transitions` 的 `2 → 1`。其占全部新增建设面积的比例为 `share_of_added_pct`，新增为 0 或缺观测时比例为 `null`。景观指标在同一共同有效范围上分年计算。`patch_density_per_km2 = patch_count / comparable_area_km2`，`largest_patch_index_pct = max_patch_area_km2 / comparable_area_km2 × 100`。有观测且该类没有斑块时三项取 `0`，无共同有效观测时三项均取 `null`。四分类林草斑块指标支持说明林草景观变化，专门的林盘指标须有独立林盘边界。

### 7.4 政策时间轴与空间叠加 `policies.json`

| `data` 字段 | 类型及含义 |
| --- | --- |
| `events` | `{event_id, title, start_year, end_year, description, source_ids, zone_ids}[]`。起止年为 integer，单年事件两年相同；末两项为 string[]；其余为 string。先按 `start_year` 再按 `event_id` 排序 |
| `overlays` | `{event_id, zone_id, unit_id, comparable_area_km2, added_km2, added_share_pct}[]`。前三项为 string，其余为 number?。每个具备叠加数据的事件、范围和统计单元一行 |

`zone_id` 连接 `policy_zones`，`source_ids` 连接 `provenance.sources`。撤县设区、交通通达、「北改」与 TOD 可按核验来源列入时间轴。无空间范围的事件 `zone_ids=[]`；范围存在而未完成统计时没有对应 `overlays` 行。分母为政策区在该统计单元内的共同有效面积，`added_share_pct = added_km2 / comparable_area_km2 × 100`。有空间交集但无共同观测时面积分母为 `0`、两项建设指标为 `null`。区级和街镇的叠加面积分别展示，重叠政策区分开统计。两期遥感只能说明全期空间对应关系，时间轴按事件证据标注。

## 8 地理探测器

`GET runs/{run_id}/drivers.json` 提供全区 500 m × 500 m 格网的单因子 q 值和双因子交互。草案用格网内「新增建设面积 / 共同有效面积 × 100」定义因变量 Y，分母为 0 的格网不参与。格网与区界相交后量算。`sample_count` 为全部参与因子共同有值的格网数，单因子和交互使用同一批格网。交互时按两个因子的分层类别交叉组合构成联合分层。样本数及 q 值均按实际计算填报。

| `data` 字段 | 类型及含义 |
| --- | --- |
| `grid_size_m`, `dependent_metric`, `sample_count` | `500`、`added_share_of_comparable_pct`、integer |
| `factors` | `DriverFactor[]`，依 `x1` 至 `x6` 排序 |
| `interactions` | `{factor_a_id, factor_b_id, q_joint, interaction_type}[]`。前两项为 string，`q_joint` 为 number?，末项为交互枚举或 `null`。每个无序因子对一次，`factor_a_id < factor_b_id`，完整六因子产生 15 对 |

`DriverFactor` 包含 `factor_id: string`、`label: string`、`variable_definition: string`、`source_ids: string[]`、`discretization: "natural_breaks" 或 "categorical"`、`cut_points: number[]`、`strata_labels: string[]`、`q: number?`。连续变量目标自然断点五级，`cut_points` 按升序记录区间边界，包含首尾界值，其长度比 `strata_labels` 多 1。区间左闭右开，末区间含上界。分类变量的 `cut_points=[]`，`strata_labels` 按实际分类发布。每个因子发布一个明确输入变量。对交通、水文等组合因子，在 `variable_definition` 写明用了哪些指标、单位和组合方式。q 值使用 `[0,1]` 比例，Y 无变异、空样本或有效分层不足时 q 取 `null`。

| 因子 | 主题 |
| --- | --- |
| `x1`, `x2` | 高程、坡度 |
| `x3`, `x4` | 主干道与地铁站可达性、距成都主城距离 |
| `x5`, `x6` | 水系距离与 TWI、产业及政策功能区 |

交互按单因子与联合分层的 q 值比较，本契约另给等于较大单因子 q 的情形定义 `no_gain`。`q_min`、`q_max`、`q_sum` 分别为两个单因子 q 值的最小值、最大值与和。单因子 q 或联合 q 缺失时，`interaction_type=null`。方法参考 [地理探测器原理与展望](https://www.geog.com.cn/article/2017/0375-5444/0375-5444-72-1-116.shtml)。

| `interaction_type` | 判定 |
| --- | --- |
| `nonlinear_weaken` | `q_joint < q_min` |
| `single_factor_weaken` | `q_min ≤ q_joint < q_max` |
| `no_gain` | `q_joint = q_max` |
| `independent` | `q_joint > q_max` 且 `q_joint = q_sum` |
| `nonlinear_enhance` | `q_joint > q_max` 且 `q_joint > q_sum` |
| `bivariate_enhance` | `q_max < q_joint < q_sum` |

前端按因子顺序构造对称热力矩阵，对角线填单因子 q，其他格填交互 q。判型与排序使用离线结果和未舍入数值，页面仅说明对空间差异的解释力。附件提及的最强驱动组合属于待实测判断。

```json
{
  "factor_a_id": "x3", "factor_b_id": "x6", "q_joint": 0.58,
  "interaction_type": "nonlinear_enhance"
}
```

示例中单因子 q 分别为 `0.28` 和 `0.21`。

## 9 专题图与文件下载

### 9.1 成果索引 `artifacts.json`

`data` 为 `{figures: Figure[], tables: TableArtifact[], files: FileArtifact[]}`。图和表均列出下表固定的 ID。文件索引只列出可直接读取的文件，`artifact_ids` 或 `artifact_id` 连接 `files`。前端使用服务器给出的 `path` 和 `filename` 下载。

| 对象 | 字段与类型 |
| --- | --- |
| `Figure` | `figure_id: string`、`title: string`、`status: "ready" 或 "not_available"`、`reason: string?`、`artifact_ids: string[]`。`ready` 时至少一个已发布文件，未发布时数组为空并给出原因 |
| `TableArtifact` | `table_id: string`、`title: string`、`status: "ready" 或 "not_available"`、`reason: string?`、`artifact_id: string?`。`ready` 时指向一份 XLSX，未发布时 `artifact_id=null` 并给出原因 |
| `FileArtifact` | `artifact_id: string`、`title: string`、`kind: FileKind`、`filename: string`、`path: string`、`media_type: string`、`size_bytes: integer`、`raster: RasterMetadata?` |
| `RasterMetadata` | `grid_id: string`、`crs: string`、`resolution_m: integer`、`band_count: integer`、`nodata: number?`、`value_unit: string?`；只用于 GeoTIFF。分类 `value_unit=class_code`，DEM `value_unit=m`，反射率等无量纲时填 `1` |

图和表的 `reason` 与 `ResourceRef` 枚举相同。`filename` 为单段文件名，只用 ASCII 字母、数字、下划线、短横线及扩展名，且批次内唯一。`path` 固定为 `runs/{run_id}/files/{filename}`。图层 PNG 直接以 `<layer_id>.png` 命名，同时登记在 `files`。源 TIFF 通过 `FileArtifact.raster` 关联 `provenance.grids`，如 DEM 使用原生网格，则在来源接口一并登记该网格。

| `FileKind` | 格式 | `media_type` | 用途 |
| --- | --- | --- | --- |
| `map_overlay`, `figure` | `.png` | `image/png` | 前者是无图框地理叠加图，后者是带标题、图例和图框的专题图 |
| `raster`, `dem` | `.tif` | `image/tiff` | 融合、特征、分类、变化、高程等地理栅格 |
| `vector_archive` | `.zip` | `application/zip` | 成套 Shapefile，至少含 `.shp`、`.shx`、`.dbf`、`.prj`、`.cpg` |
| `table` | `.xlsx` | `application/vnd.openxmlformats-officedocument.spreadsheetml.sheet` | 分析汇总表 |
| `report` | `.docx` | `application/vnd.openxmlformats-officedocument.wordprocessingml.document` | 综合分析报告 |

`FileArtifact` 示例。

```json
{
  "artifact_id": "lulc-2021-30m",
  "title": "2021 年四类分类图",
  "kind": "raster",
  "filename": "lulc_2021_30m.tif",
  "path": "runs/mock-xindu-v1/files/lulc_2021_30m.tif",
  "media_type": "image/tiff",
  "size_bytes": 24576,
  "raster": {
    "grid_id": "grid_30m", "crs": "EPSG:32648", "resolution_m": 30,
    "band_count": 1, "nodata": 0, "value_unit": "class_code"
  }
}
```

### 9.2 六组专题图与三张主表

| `figure_id` | 主题 | 页面结构化数据 |
| --- | --- | --- |
| `fig01_features` | 双期假彩色、15 m 融合、指数与纹理展示 | `layers`、`provenance` |
| `fig02_ablation` | SVM、RF、OBIA-Stacking 局部对比 | `accuracy` |
| `fig03_landuse_transitions` | 四类地图与转移桑基图 | `layers`、`transitions` |
| `fig04_township_centroids` | UEII、双期建设面积、重心与椭圆 | `expansion`、`terrain`、`layers` |
| `fig05_terrain_flood` | 地形沙盘、水系暴露与建设变化 | `terrain`、`flood`、`layers` |
| `fig06_drivers` | 单因子 q 与交互矩阵 | `drivers` |

附件提出「6 图 3 表」，接口草案把三张主表定为以下名称。实际图、表与页面采用同批数据。

| `table_id` | 表名 | 与页面字段的对应 |
| --- | --- | --- |
| `table01_accuracy` | 分类精度与消融对照 | `accuracy`，包含混淆矩阵、分地类指标和各模型汇总 |
| `table02_township_expansion` | 九街镇多维扩张统计 | `expansion` 为主，可含 `lei`、`terrain`、`flood`、`landscape` 分表，保留区级独立汇总 |
| `table03_drivers` | 地理探测器驱动因子 | `drivers`，包含因子定义、单因子 q 与因子对 q |

## 10 前端联调与成果验收

### 10.1 页面取数顺序

| 页面或组件 | 数据依赖 | 联调要点 |
| --- | --- | --- |
| 项目概览 | `manifest` → `provenance`、`expansion` | 展示真实影像日期、统一边界年份、区级净增和有效覆盖 |
| 双期分类地图与变化地图 | `layers` → 图层资源 | 30 m 双期同范围对照，15 m 只在 2021 选择；用当前图层所属图例 |
| 街镇地图与表格 | `layers` → `townships` GeoJSON，另读 `expansion` | 同一 `unit_id` 触发高亮、弹窗和行选中 |
| 精度与算法对比 | `accuracy` | 矩阵行真列测；缺类、未达最低、未达优化目标分别显示 |
| 桑基与扩张模式 | `transitions`、`lei`、对应图层 | 按区或街镇切换；无共同观测显示缺测，有观测的零变化显示 `0` |
| 地形与水系 | `terrain`、`flood`、对应图层、`artifacts` | 用 `dem_artifact_id` 找 GeoTIFF；缓冲距离与图层筛选同步 |
| 耕地、政策与驱动因素 | `landscape`、`policies`、`drivers` | 展示数据来源、参考用地类型、空间叠加与 q 值；保留因果解释边界 |
| 成果中心 | `artifacts` | 图、表、栅格、矢量包与报告分组，按状态启用预览或下载 |

### 10.2 请求示例

下面两步演示静态 Mock 批次。实际请求从清单读取路径。

```http
GET /api/v1/manifest.json HTTP/1.1
Host: localhost:5173
Accept: application/json
```

已发布的 Mock 清单中，`release_state` 为 `published`、`data_origin` 为 `mock`、`run_id` 为 `mock-xindu-v1`。例如 `resources.policies` 为下列对象。

```json
{"status":"ready","path":"runs/mock-xindu-v1/policies.json","reason":null}
```

```http
GET /api/v1/runs/mock-xindu-v1/policies.json HTTP/1.1
Host: localhost:5173
Accept: application/json
```

`200` 响应示例。

```json
{
  "run_id": "mock-xindu-v1",
  "data": {
    "events": [
      {
        "event_id": "mock-planning-event",
        "title": "联调规划事件",
        "start_year": 2017,
        "end_year": 2021,
        "description": "用于检查政策时间轴和无空间范围的展示状态。",
        "source_ids": ["mock-policy-note"],
        "zone_ids": []
      }
    ],
    "overlays": []
  }
}
```

如果同一清单中的 `resources.flood` 显示尚未计算，则将该面板标为不可用，路径为空时无需发请求。

```json
{"status":"not_available","path":null,"reason":"not_computed"}
```

### 10.3 发布与前端验收项

- 清单中的每个 `ready` 路径返回 200，资源文件属于当前批次。未发布清单可正常返回 200；`not_available`、读取 404、页面尚在加载和真实零值各有独立状态。
- 区界和街镇使用 2021 年统一口径。街镇 GeoJSON 正好 9 个要素，与 `expansion.townships` 的 `unit_id` 一一对应。地图坐标为经度在前，跨期对比使用同一网格和面积口径。
- 分类编码为 `1–4`，透明 NoData 不参与计算；转移矩阵全表面积等于共同有效面积。矩阵中的新增、减少、持续建设和持续非建设能与 `expansion` 对上；区级面积等于各街镇求交面积之和，面积容差沿用首版 `max(1e-6 km², 对应区级面积 × 1e-6)`。
- OA 与矩阵一致；独立留出样本缺类时显示评价不完整，`0.75`、`0.88` 恰等于门槛时分别不满足对应的严格大于条件。三模型对比以共同留出集为准。
- LEI `0`、`50`、大于 `50` 和环内无共同观测各有对应结果。地形分带新增面积和全期新增面积一致，洪涝比例用各自可比面积，GeoDetector 热图对称且对角为单因子 q。
- 所有图表、下载文件与来源信息归属同一个 `run_id`；按清单区分 `mock` 与 `observed`，报告中的定量结论只引用核验后的真实批次。

## 11 与离线流水线的交接

| 接口数据 | 现有首版可参考的文件或处理 | 优化版离线侧需提供 |
| --- | --- | --- |
| 发布与来源 | `reports/acceptance/run-manifest.json`、`data/catalog/scenes.csv`、预处理报告结构 | 本批次真实输入、处理参数、实际文件与验收记录；入口清单按第 2 节组织 |
| 边界与网格 | `data/processed/boundaries/xindu_2021.gpkg`、`data/processed/grids/grid_30m.json`、`grid_15m.json` 的文件约定 | 已核验 2021 区与街镇边界、统一网格与 GeoJSON 发布文件 |
| 分类图与精度 | `outputs/rasters/lulc_{year}_final_30m.tif`、`outputs/tables/confusion_{year}_{variant}.csv`、`reports/accuracy/evaluation_{year}.json` 的位置和结构 | 按四类输出新成果，提供 1992 年 30 m 与 2021 年 30 m/15 m、独立验证、Kappa 和消融对照 |
| 建设变化与街镇统计 | `outputs/rasters/change_1992_2021_30m.tif`、`outputs/tables/{district,township}_change_1992_2021.csv` 的字段契约 | 以四类结果重做共同有效变化和面积核对，补 K 与持续非建设面积 |
| 专题分析和制图 | 首版 QGIS 地图、统计连接和图件导出约定 | 生成转移矩阵、LEI、DEM/TWI、耕地与政策叠加、GeoDetector 和六组专题图等优化版成果 |

截至 2026-11-08 的工作区检查，活动影像登记为指定日期的 L1T/L1TP，成果目录中可见输入和工具预览，尚无优化版分类栅格、统计表或接口发布清单。方案里的百分比、重心方向和因子排名属于预期分析，必须等真实成果核验后填报。

主要依据为《成都市新都区遥感分类与多维城市扩张分析 团队执行方案》第 1–6 节，以及仓库的 [首版公共数据与接口契约](03-contracts.md)、[项目配置](../configs/project.toml) 与 [QGIS 开发指南](qgis-development-guide.md)。
