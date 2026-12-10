# 2026-11-19 公开 DEM、河网与 22 维交接

## 来源、时期与坐标核验

| 内容 | DEM | 河网 |
| --- | --- | --- |
| 数据集 | Copernicus GLO-30 Public，AWS 2021 release | HydroRIVERS v1.0，亚洲 |
| 官方入口 | [AWS 公开登记](https://registry.opendata.aws/copernicus-dem/)；[Copernicus 产品说明](https://dataspace.copernicus.eu/explore-data/data-collections/copernicus-contributing-missions/collections-description/COP-DEM) | [HydroSHEDS 产品页](https://www.hydrosheds.org/products/hydrorivers)；[技术文档](https://data.hydrosheds.org/file/technical-documentation/HydroRIVERS_TechDoc_v10.pdf) |
| 发布/观测时期 | AWS 2021 版；TanDEM-X 主要观测 2011—2015，补洞可能使用更早数据，未核定逐像元日期 | 技术文档日期 2019-10；HydroSHEDS/SRTM 派生河道，流量参考期为 1971—2000 长期平均，未提供逐河段实测年份 |
| 原始水平坐标 | GeoTIFF 实测 EPSG:4326，WGS84，经纬度 | 原始 SHP 的 .prj 和读取结果核验为 WGS84 / EPSG:4326 |
| 垂直坐标/单位 | 官方规定 EGM2008 正高，EPSG:3855，米；GeoTIFF 仅编码水平 CRS，不能声称垂直 CRS 已写入文件 | 不适用；河距计算前投影到 EPSG:32648，单位米 |
| 源分辨率/尺度 | 1 角秒，约 30 m；3600×3600 COG 瓦片，AREA_OR_POINT=Point | 15 角秒 HydroSHEDS 派生，属区域尺度；筛选阈值为上游面积至少 10 km² 或平均流量至少 0.1 m³/s |
| 用途限制 | 包含建筑和植被的 DSM，不是移除地物后的裸地 DTM | 模型化河道中心线，不代表完整地方灌溉渠网或河岸线 |

不能把发布日期、HTTP 修改时间、下载日期当作地物观测年份。两期共用这些静态参考源，不将其登记为“1992 年地形”或“2021 年实测河道”。尤其 2011—2015 的 DSM 可能包含 1992 年以后建筑高度，对历史分类存在时间信息混入风险；本次没有据此训练或宣称模型精度提高。数据尺度对地方应用的限制也见 [HydroSHEDS 官方 FAQ](https://www.hydrosheds.org/faq)。

## 原件与处理件

- DEM 原件位于 `data/raw/dem/copernicus_glo30_2021/`，瓦片为 N30/E103、N30/E104。官方 COG 排列方式见 [分发说明](https://copernicus-dem-30m.s3.amazonaws.com/readme.html)。
- 河网原始亚洲 ZIP 和解压件位于 `data/raw/drivers/hydrorivers_v10_as/`，保留成套原 SHP/DBF/SHX/PRJ 及其他附属文件。
- 原始下载记录保存实际 URL、字节数、服务器 ETag/内容 SHA1 与本地 SHA-256；只有完整校验通过的文件进入计算。网络传输中断的残片不作为输入。
- 可共享的原件 URL/大小/校验值见 [源文件校验清单](references/terrain-hydro-source-checksums.json)。实际下载时间及响应另存本机 `reports/data/2026-11-19-terrain-hydro-downloads.json`。
- DEM 拼接件保存为 `data/processed/ancillary/copernicus_glo30_mosaic.tif`，保持源经纬度网格，再由计算入口按目标网格重投影。
- 河网派生件为 `data/processed/ancillary/hydrorivers_v10_xindu_30km.gpkg`，图层 `rivers`，EPSG:32648。选取研究网格外扩 30 km 内相交的完整原河段，保留 HYRIV_ID，不按区界截断河段。

Copernicus 数据按其免费公开许可使用，后续分发派生成果应保留供应方规定的归属声明。HydroRIVERS 按 HydroSHEDS 许可使用并注明来源；技术文档和原始来源链接随登记保留。本次仅本地处理，未发布数据或成果。

## 四项计算口径

参数登记在 `configs/optimized_classification.toml` 的 `terrain_hydro` 表，实现为 `src/rs_urban/optimized_classification/terrain_hydro.py`。

1. **elevation_m：** 源 DEM 双线性重投影到目标网格，按既有方法进行 5×5 有效像元平滑；结果仍为 EGM2008 地表高度，未实施建筑/植被移除。
2. **slope_deg：** 平滑高程在米制网格上的梯度，取 arctan 后转换为度。
3. **twi：** 在外扩约 2010 m 的网格上执行 Priority-Flood 填洼、D8 汇流，按 `ln(accumulation_cells × resolution_m / max(tan(slope), 0.001))` 计算后裁回。30 m 为 67 格缓冲，15 m 为 134 格。它是局部缓冲 TWI，不是完整上游流域推导。
4. **river_distance_m：** 每个像元中心到所选河网真实线几何的精确平面欧氏距离；不是到栅格化河道像元的近似距离。计算后核对最大距离小于 30 km 选择缓冲，验证邻近线搜索没有因区界裁切遗漏。

每个分辨率只计算一套共同静态四波段，30 m 两个年份复用相同文件。15 m 是对约 30 m 源 DEM 的重采样，不能当作新增 15 m 独立地形观测；5×5 平滑窗在两种网格分别为 150 m 和 75 m，元数据显式登记。

## 完整交接与检查

计算后按冻结顺序将四项追加到既有 18 项光谱/纹理，写入：

```text
data/processed/optimized_classification/{year}/{resolution}m/
  features.tif            # 22 个 Float32 波段，NoData=-9999
  valid_features.tif      # 1 有效，0 区内缺测，255 区外
  features.json           # xindu_f22_v1，来源、时期、参数和限制
```

任一变量缺测则整组 22 项按共同有效掩膜标记，不以零代替缺测。来源时期不确定性作为元数据保留，与技术文件完整性分开。2021/15 m 的融合来源限制也继续保留，原 18 维、19 维文件和冻结样本不改写。

```powershell
. .\activate-rs-city.ps1
# 先将已校验原件及本次下载记录放到对应 data/raw、reports/data 目录。
python tools/features/terrain_hydro/prepare_terrain_hydro_sources.py
python -m rs_urban.optimized_classification.terrain_hydro --resolution 30
python -m rs_urban.optimized_classification.terrain_hydro --resolution 15
```

实际来源、覆盖和校验记录以 `reports/data/2026-11-19-terrain-hydro-*.json` 为准；本次已用现有 `load_inputs` 核对三个网格的全部 22 波段、元数据、有效值和空间网格，并在 `.venv` 运行全量检查，结果如下。原始 L2、模型/raw、独立验证与正式边界年份等未由本次 DEM/河网下载解决。

## 实测结果

- 3 个原始文件共 178,093,501 字节，两个 DEM 的服务器 MD5/ETag、河网包内容 SHA1 全部一致；ZIP CRC 检查通过。传输中断已通过缺失字节重取恢复，不完整文件未进入计算。
- DEM 原始水平 CRS 读取为 EPSG:4326。河网原始 .prj 读取为 EPSG:4326，投影处理件为 EPSG:32648，699 条入选河段几何均有效；保留跨越筛选边框的完整线。
- 1992/30 m、2021/30 m、2021/15 m 的 `load_inputs` 全部通过，分别保留 548264、548909、2173378 个有效像元，没有因补齐后四项损失前置有效像元。
- 原 18 项在有效区域逐值相同；同网格两期的静态四项在共同有效区逐值相同；19 维基线、原标签和冻结分组未改写。
- 每个网格抽查 24 个像元，以全部入选原始线直接求最近距离作对照，最大数值差小于 0.00012 m。这只验证计算舍入误差，不代表河道位置具有毫米级精度。
- 30 m 有效区地表高程约 466.00—589.98 m，坡度约 0.0018—23.83°，TWI 约 4.35—22.73，距河网最大约 3832.27 m；15 m 对应约 465.03—591.84 m、0—34.13°、3.10—23.63、3829.19 m。
- 全量测试 183 项：**179 通过、3 失败、1 跳过**；优化版 50 项全部通过。剩余失败为原始 L2 登记、波段和 MTL 缺失，跳过为缺原件的实景窗口。
- 运行中仍有 pyogrio 的 GDAL 数据目录探测告警和依赖弃用告警；GDAL 数据文件实际存在，读取 CRS、投影和本次真实计算均通过，未将告警描述为零警告。

详细证据：`reports/data/2026-11-19-complete-feature-checks.json`、`2026-11-19-download-integrity.json`，全量测试日志为 `.cache/terrain-hydro-20261119/pytest.log`。本次只计算协变量和进行检查，没有训练真实模型或给出新的分类精度。
