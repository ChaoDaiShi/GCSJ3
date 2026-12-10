# 源码与运行入口

在仓库根目录用 `. .\activate-rs-city.ps1` 激活环境。`src/` 的编号脚本负责读取参数和调度；业务实现放在 `rs_urban/`。测试见 [测试索引](../tests/README.md)，类别、网格和文件格式见 [公共契约](../docs/03-contracts.md)。

## 基线流程

| 脚本 | 实现位置 | 产出 |
| --- | --- | --- |
| [01_preprocess.py](01_preprocess.py) | [preprocess.py](rs_urban/preprocess.py) | 边界、公共网格、有效地表反射率与 2021 年 15 m 融合。 |
| [02_samples.py](02_samples.py) | [samples.py](rs_urban/samples.py) | 19 维特征、纯度过滤、按地块组划分的训练和留出样本。 |
| [03_classify.py](03_classify.py) | [classify.py](rs_urban/classify.py) | 分年训练像元随机森林，按窗口推断分类图。 |
| [04_evaluate.py](04_evaluate.py) | [evaluate.py](rs_urban/evaluate.py) | Sieve、矢量化、内部空间留出评价。 |
| [05_analyze.py](05_analyze.py) | [analyze.py](rs_urban/analyze.py) | 两期变化、全区和 9 街镇面积统计及面积平衡。 |

已登记对应的真实输入后，按顺序运行。`boundaries` 只做一次，`pansharpen` 只在需要 2021 年 15 m 对照时执行。重跑会写入配置指定的本机成果目录。

```powershell
python -B src/01_preprocess.py --step boundaries
foreach ($year in 1992, 2021) {
    python -B src/01_preprocess.py --step surface --year $year
    python -B src/02_samples.py --year $year
    python -B src/03_classify.py --year $year
    python -B src/04_evaluate.py --year $year
}
python -B src/05_analyze.py
```

## 优化分类

入口为 [`python -B -m rs_urban.optimized_classification --help`](rs_urban/optimized_classification/__main__.py)，配置见 [optimized_classification.toml](../configs/optimized_classification.toml)。

| 模块 | 职责 |
| --- | --- |
| [features.py](rs_urban/optimized_classification/features.py) · [terrain_hydro.py](rs_urban/optimized_classification/terrain_hydro.py) | 18 维光谱、指数与纹理，以及 4 项地形水文因子。 |
| [baselines.py](rs_urban/optimized_classification/baselines.py) | 像元 SVM 和随机森林的同批对照。 |
| [objects.py](rs_urban/optimized_classification/objects.py) | SLIC 划分地块内超像素与全图分割，生成对象特征。 |
| [stacking.py](rs_urban/optimized_classification/stacking.py) | RF、LightGBM、CatBoost 和逻辑回归元模型；按地块组分折。 |
| [postprocess.py](rs_urban/optimized_classification/postprocess.py) · [evaluation.py](rs_urban/optimized_classification/evaluation.py) | DenseCRF 空间调整及固定留出集精度评价。 |

## 专题分析与发布

[06_bcd.py](06_bcd.py) 是 B/C/D 工作流入口，按 [B/C/D 使用说明](../docs/12-bcd-workflow.md) 选择步骤。将已有实景批次导出到前端的脚本见 [网页成果工具](../tools/README.md#网页成果)。

## 不透水面二分类

使用 `python -B -m rs_urban.impervious`。模块在 [impervious/](rs_urban/impervious/)，分为数据对齐、标签筛选、模型和工作流。样本字段、冻结步骤、独立判读与复算见 [不透水面实验](../docs/18-impervious-label-first.md)。
