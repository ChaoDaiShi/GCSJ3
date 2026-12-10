# F 盘项目环境与依赖安装

本项目在 `F:/工程实践3/.venv` 使用 Python 3.11 的 **Conda 虚拟环境**。这里选择 Conda 是为了将 GDAL/PROJ/GEOS 和 DenseCRF 的 Windows 原生库与 Python 包一起管理；该目录不依赖 C 盘用户 Python 包，且被 Git 忽略。QGIS 桌面仍使用其独立的原生环境。

**2026-11-19 后续：** 公开 DEM/河网已取得并完成后四项，三个完整 22 维网格均通过输入检查。下面的 18 维步骤作为影像特征前置阶段保留；完整步骤和最新检查见 [公开源与 22 维交接](16-terrain-hydro-sources.md)。

## 使用已安装环境

```powershell
Set-Location -LiteralPath 'F:\工程实践3'
. .\activate-rs-city.ps1
python -c "import sys,site; print(sys.executable); print(site.ENABLE_USER_SITE)"
python -m pip check
```

解释器应为 `F:/工程实践3/.venv/python.exe`，用户站点应为 `False`。这是 Conda 的 Windows 目录结构，解释器不在 `.venv/Scripts/python.exe`。编辑器选择前一个解释器。

激活脚本会设置 F 盘 GDAL/PROJ 数据位置、项目 `src` 路径、`PYTHONNOUSERSITE=1`、pip 缓存、临时目录、Matplotlib 和 Numba 缓存。这些设置只作用于当前 PowerShell 会话，不修改系统 Python、C 盘安装或系统 PATH。

通用临时目录为 `F:/rs-tools/tmp/gcsj3`，joblib 并行内存映射目录为 `F:/rs-tools/tmp/gcsj3-joblib`。后者使用 ASCII 路径，因为本次安装的 loky 资源追踪协议用 ASCII 编码目录名；项目本身继续保留中文路径。此问题已在新环境的实际 Stacking 测试中定位。

## 重建和安装

```powershell
.\setup-environment.ps1
```

首次运行时，脚本先依据 `conda-win-64.lock.txt` 安装已固定构建的 conda-forge 原生依赖；已有项目 Conda 环境时保留原生包，再执行：

```powershell
. .\activate-rs-city.ps1
python -m pip install -r requirements.txt
python -m pip check
```

`requirements.txt` 是 Python 依赖入口。Windows 上不能仅在任意系统 Python 中执行这条 pip 命令就认为 GDAL 和 DenseCRF 的原生环境已经就绪；先运行项目安装脚本。`requirements-lock.txt` 记录本次实际 Python 包版本，`conda-win-64.lock.txt` 固定原生包的具体构建，仅用于 Windows x64。`environment.yml` 汇总基线与优化版的 Conda 直接依赖；Windows 安装脚本使用 `conda-win-64.lock.txt` 固定原生库构建。

安装脚本使用 `F:/rs-tools/bin/micromamba-2.0.5.exe`，工具来源为官方分发：

```text
https://micro.mamba.pm/api/micromamba/win-64/2.0.5
archive sha256: 73ca8990ac0bbd2249365158d34c5231688f3a6cc0acddad87cd3dd49523a1fa
```

新机器先将对应工具安装到上述 F 盘位置，或用脚本 `-Micromamba` 参数指定实际工具。Micromamba 的前缀创建用法见 [官方文档](https://mamba.readthedocs.io/en/latest/user_guide/micromamba.html)。安装脚本将规格文件暂存到 F 盘 ASCII 路径，项目环境前缀仍保持在本项目中。

## 可计算特征

新增入口为 `rs_urban.optimized_classification.features`，不执行分类或训练：

```powershell
python -m rs_urban.optimized_classification.features --year 1992 --resolution 30
python -m rs_urban.optimized_classification.features --year 2021 --resolution 30
python -m rs_urban.optimized_classification.features --year 2021 --resolution 15
```

15 m 入口会生成 `data/processed/optimized_classification/2021/15m/delivery_valid_15m.tif`。该掩膜从交付 30 m 有效范围最近邻映射，并结合融合影像自身 NoData；它不提供缺失的原始 PAN QA 证据。

部分交接写为：

```text
data/processed/optimized_classification/{year}/{resolution}m/
  spectral_texture18.tif
  valid_spectral_texture18.tif
  spectral_texture18.json
```

前 18 项为 6 波段、7 个指数、3 个 GLCM 纹理和 2 个 NIR 窗口统计。GLCM 使用 NIR 5×5、16 级量化、4 个方向、对称矩阵，每方向单独归一化并计算统计量后取方向平均。方差为灰度边缘分布方差，熵为 log2。窗口边缘裁切，缺测像元不参加有效共现对。参考 [scikit-image 对 GLCM 的定义](https://scikit-image.org/docs/stable/api/skimage.feature.html#skimage.feature.graycomatrix)。实现用 Numba 加速并使用两行 halo，测试与独立逐窗计算对照，保证分块不改变结果。

单独执行前置步骤仅产生 18 维，不填零、不以局部标准差冒充 GLCM，不将部分文件命名为完整 22 维 `features.tif`。2026-11-19 已另行以公开静态 DEM/河网生成 `elevation_m`、`slope_deg`、`twi`、`river_distance_m` 并完成拼接，完整步骤见文档 16。2021 年 15 m 的原始融合来源限制继续保留。

## 检查

```powershell
python -B -m pytest -q -ra -p no:cacheprovider --basetemp F:/rs-tools/tmp/gcsj3-project-tests
```

### 2026-11-18 的安装与部分特征检查记录

实际安装和检查证据见 `reports/data/2026-11-18-project-environment.json`、`reports/data/2026-11-18-partial-features.json` 及 `.cache/optimized-features-environment/`。真实原始数据缺失导致的验收失败与软件错误分开记录。

本次新环境全量测试 **180 项：176 通过、3 失败、1 跳过**，其中优化版 47 项全部通过。失败为原始 L2 登记、波段与 MTL 缺失，跳过为缺原始 L2 的实景窗口。DenseCRF 原生扩展已安装并通过实际推断测试，PROJ 坐标转换及 pip check 通过。14 个直接验证的 GIS/ML/Numba/CRF 模块均从本项目 `.venv` 导入。

真实特征计算结果：

| 网格 | 有效像元 | 已完成 |
| --- | ---: | --- |
| 1992 / 30 m | 548264 | 18 项，SR 交付来源 |
| 2021 / 30 m | 548909 | 18 项，SR 交付来源 |
| 2021 / 15 m | 2173378 | 18 项，交付融合来源待原件核验 |

5 项新增数值/文件测试通过，覆盖常量、棋盘格、有效配对、缺测、分块边界和 15 m 掩膜；另在三个真实网格各抽 12 个窗口对照独立逐窗计算，最大绝对误差小于 1.2e-7。所有有效像元的 18 个值均有限、非 NoData，无效像元全部为 NoData。源交付 152 项清单、原 19 维特征和冻结组映射再次核对未变。
