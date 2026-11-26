# 公开 DEM/河网接入与四项特征补齐

**目标：** 下载真实公开源，记录版本/观测时期/坐标与许可；补齐三个网格的四项地形水文变量并通过完整 22 维输入检查。

**边界：** 不使用子智能体，不安装新依赖，不训练模型、不重划样本、不自动修复原始几何。数据、缓存留在 F 盘。原始 19 维与已生成 18 维保持原件；新成果进入独立完整交接。

## 数据来源与用途

- Copernicus GLO-30 AWS 2021 release，N30/E103 与 N30/E104 两个 COG 瓦片。水平 WGS84、EGM2008 正高、单位米；实际观测以 2011—2015 为主，是含建筑与植被的 DSM。不能登记成 1992/2021 各期实测裸地地形。
- HydroRIVERS v1.0 亚洲原始 SHP 包，原始 WGS84；技术文档版本日期 2019-10，15 arc-second HydroSHEDS 派生，流量依据 1971—2000 长期平均。作为共同区域静态河网，不宣称具体年份实测河道或完整灌溉渠网。
- 原始文件及官方文档、URL、HTTP 元数据、下载日期和 SHA-256 保存于 raw 与报告；派生投影/筛选/拼接文件保存于 processed/ancillary。

## 顺序步骤

- [x] 下载两个 DEM 瓦片、HydroRIVERS 亚洲包和官方技术说明；检查完整性、真实 CRS、单位、覆盖和几何。
- [x] 生成 DEM 拼接件与覆盖目标网格外扩 30 km 的河网子集；不裁断源线段，保留 HYRIV_ID。
- [x] 先添加平面坡度、TWI、精确点线距离、网格交接及缺测传播测试，观察失败。
- [x] 复用现有 DEM 重投影/5×5 平滑/Priority-Flood+D8/TWI 算法；缓冲统一为约 2010 m，15 m 网格为 134 格。
- [x] 距河流距离用 EPSG:32648 像元中心到真实河网线的精确欧氏距离；核对所选河网缓冲足以覆盖最近邻。
- [x] 每个分辨率只计算一套共同静态四波段；按既定顺序追加到各期 18 维，输出 features.tif、valid_features.tif、features.json。
- [x] 用现有 load_inputs 对三个完整 22 维交接逐块检查；独立抽查坡度/距离、同网格跨年静态值相同及原样本未变。
- [x] 在项目 .venv 运行全量检查，保留原始 L2 缺口造成的失败/跳过，更新来源与科学限制及剩余清单。

## 归属

- 实现：src/rs_urban/optimized_classification/terrain_hydro.py。
- 测试：tests/optimized_classification/test_terrain_hydro.py。
- 参数：configs/optimized_classification.toml 的 terrain_hydro 表。
- 来源与实测：reports/data/2026-11-19-*、docs/16-terrain-hydro-sources.md。
- 原始产品、派生数据、完整特征栈与环境不进入 Git。
