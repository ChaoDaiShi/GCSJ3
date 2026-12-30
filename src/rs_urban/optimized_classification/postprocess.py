"""阶段 C07: 有效域 DenseCRF 空间与光谱条件随机场后处理模块。

依据 2026-11-10 优化分类并发开发计划 (C07 契约规范)，读取 C06 阶段输出的 4 波段概率栅格
与 22 维标准特征中的 NIR/Red/Green 波段，构建由负对数概率组成的一元能量项以及结合
空间距离 (sigma_s=90m) 与空间-光谱双边核 (sigma_b=240m, sigma_r=0.10) 的成对势项，
仅在有效掩膜域 (valid_mask == 1) 内执行均值场推断，输出 Byte 类型四分类最终图
(final/lulc_{year}_{resolution_m}m.tif，类别 1..4，NoData 0) 与资源报告 (postprocess.json)。
可导入 pydensecrf 时调用其 DenseCRF，否则使用下方 NumPy/SciPy 实现。
运行报告的 implementation 字段区分两条路径，大图稀疏近似仅用于后者。
"""

from __future__ import annotations

import json
import logging
import time
import tracemalloc
from pathlib import Path
from typing import Any

import numpy as np
import rasterio

from rs_urban.contracts import ProjectContext
from rs_urban.optimized_classification.contracts import (
    CLASS_ORDER,
    FEATURE_NAMES,
    Inputs,
    StackingFiles,
)

logger = logging.getLogger(__name__)

# 尝试检测外部 pydensecrf 依赖
try:
    import pydensecrf.densecrf as dcrf  # type: ignore

    _HAS_PYDENSECRF = True
except ImportError:
    dcrf = None  # type: ignore
    _HAS_PYDENSECRF = False


class DenseCRF:
    """在有效像元上用 NumPy/SciPy 执行均值场推断。

    每列对应一个有效像元。节点数不超过 4,000 时计算所有节点对的核权重，
    超过时分别为每个核建立近邻表。截断会改变参与更新的节点集合，
    因此不能假定两种实现逐像元一致。
    """

    def __init__(self, n_nodes: int, n_classes: int) -> None:
        """初始化 DenseCRF 实例。

        Args:
            n_nodes: 参与推断的有效节点（像元）数量 N。
            n_classes: 目标分类类别数量 C。
        """
        self.n_nodes = int(n_nodes)  # 有效像元节点数。
        self.n_classes = int(n_classes)  # 节点可选的类别数。
        self.unary: np.ndarray | None = None  # 各节点各类别的分类代价。
        self.pairwise: list[tuple[np.ndarray, float]] = []  # 各高斯核的尺度化特征与相容性权重。

    def setUnaryEnergy(self, unary: np.ndarray) -> None:
        """设置节点一元能量矩阵。

        Args:
            unary: 形状为 (n_classes, n_nodes) 的 Float32 能量矩阵，通常为 -log(P)。
        """
        unary_arr = np.ascontiguousarray(unary, dtype=np.float32)
        if unary_arr.shape != (self.n_classes, self.n_nodes):
            raise ValueError(
                f"Unary shape {unary_arr.shape} does not match (n_classes={self.n_classes}, n_nodes={self.n_nodes})"
            )
        self.unary = unary_arr

    def addPairwiseEnergy(self, feats: np.ndarray, compat: float = 1.0) -> None:
        """添加高斯核成对势项。

        核函数定义为: k(f_i, f_j) = exp(-0.5 * ||f_i - f_j||^2)。
        采用 Potts 兼容性模型，相邻相似节点相互激励同类。

        Args:
            feats: 形状为 (dim, n_nodes) 的特征坐标矩阵（已除以相应尺度 sigma）。
            compat: Potts 模型相容性权重系数。
        """
        feats_arr = np.ascontiguousarray(feats, dtype=np.float32)
        if feats_arr.shape[1] != self.n_nodes:
            raise ValueError(
                f"Feats node count {feats_arr.shape[1]} does not match n_nodes {self.n_nodes}"
            )
        self.pairwise.append((feats_arr, float(compat)))

    def inference(self, n_iter: int = 5) -> np.ndarray:
        """执行指定轮次的均值场推断。

        Args:
            n_iter: 迭代轮数（默认 5）。

        Returns:
            np.ndarray: 形状为 (n_classes, n_nodes) 的后验概率分布矩阵 Q，每列和为 1。
        """
        if self.unary is None:
            raise ValueError("Unary energy must be set before running inference.")

        # 初始化 Q_0: softmax(-U)
        neg_u = -self.unary
        neg_u -= np.max(neg_u, axis=0, keepdims=True)
        q = np.exp(neg_u)
        q /= np.sum(q, axis=0, keepdims=True)

        active_pairwise = [(f, w) for f, w in self.pairwise if w != 0.0]
        if not active_pairwise or n_iter <= 0:
            return q

        n = self.n_nodes
        c = self.n_classes

        # 小图幅预计算稠密高斯核；大图幅改用 3σ 截断的近邻稀疏核，避免 n² 内存。
        dense_kernels: list[tuple[np.ndarray, float]] = []
        sparse_kernels: list[tuple[np.ndarray, np.ndarray, float]] = []
        for feats, compat in active_pairwise:
            if n <= 4000:
                diff = feats[:, :, None] - feats[:, None, :]
                dist_sq = np.sum(diff**2, axis=0)
                dense_kernels.append((np.exp(-0.5 * dist_sq), compat))
            else:
                from scipy.spatial import cKDTree
                # 查询点也在树中，48 个候选通常含自身。下面汇总时减去自身的概率向量。
                neighbours = min(48, n - 1)
                tree = cKDTree(feats.T.astype(np.float64))
                distances, indices = tree.query(feats.T, k=neighbours, workers=-1)
                distances = distances.astype(np.float32)
                weights = np.exp(-0.5 * distances**2)
                # 在已选候选中将归一化距离超过 3 的权重置零。双边核距离还包含光谱差。
                weights[distances > 3.0] = 0.0
                sparse_kernels.append((indices.astype(np.int32), weights, compat))

        for _ in range(n_iter):
            # total_message 累加其他像元对各类别的支持，空间或光谱越相似，贡献通常越大。
            total_message = np.zeros((c, n), dtype=np.float32)
            q_t = q.T.astype(np.float32)  # shape (n, c)

            for kernel, compat in dense_kernels:
                # 空间卷积消息传递: (K @ Q.T - Q.T).T (扣除自身节点)
                total_message += compat * (kernel @ q_t - q_t).T
            for indices, weights, compat in sparse_kernels:
                msg = np.empty((n, c), dtype=np.float32)
                # 近邻表在整个有效域建立。分批只限制临时数组大小，不切断跨批邻接关系。
                block = 100_000
                for start_idx in range(0, n, block):
                    end_idx = min(start_idx + block, n)
                    # qn 的轴依次为中心像元、候选邻居、地类。沿邻居轴加权求和。
                    qn = q_t[indices[start_idx:end_idx]]
                    msg[start_idx:end_idx] = (
                        np.einsum('bk,bkc->bc', weights[start_idx:end_idx], qn) - q_t[start_idx:end_idx]
                    )
                total_message += compat * msg.T

            # 更新未归一化对数概率并重新进行 softmax 归一化
            logits = -self.unary + total_message
            logits -= np.max(logits, axis=0, keepdims=True)
            q = np.exp(logits)
            q /= np.sum(q, axis=0, keepdims=True)

        return q


def refine_classification(
    ctx: ProjectContext,
    inputs: Inputs,
    stacking: StackingFiles,
    out_dir: Path,
    **kwargs: Any,
) -> Path:
    """对 Stacking 概率栅格应用 DenseCRF 空间-光谱后处理，生成最终分类图。

    Args:
        ctx: 项目全局运行上下文 (ProjectContext)。
        inputs: C02 阶段标准特征接入产物 (Inputs)。
        stacking: C06 阶段 Stacking 预测产物 (StackingFiles)。
        out_dir: 输出目录 (若未以 final 结尾将自动创建 final 子目录)。
        **kwargs: 支持覆盖配置文件中的 CRF 科学超参数：
            - unary_min_prob (float): 一元概率下界截断 (默认 1e-6)。
            - iterations (int): 均值场推断轮次 (默认 5)。
            - spatial_weight (float): 空间势项权重 (默认 3.0)。
            - spatial_sigma_m (float): 空间核特征尺度（米，默认 90.0）。
            - bilateral_weight (float): 双边势项权重 (默认 5.0)。
            - bilateral_spatial_sigma_m (float): 双边核空间尺度（米，默认 240.0）。
            - bilateral_spectral_sigma (float): 双边核光谱尺度（默认 0.10）。

    Returns:
        Path: 最终生成的 Byte 分类图路径 (final/lulc_{year}_{resolution_m}m.tif)。

    Raises:
        FileNotFoundError: 当概率图、有效掩膜或特征栅格不存在时。
        ValueError: 当有效掩膜中不存在任何有效像元时。
    """
    target_dir = Path(out_dir)
    if target_dir.name != "final":
        target_dir = target_dir / "final"
    target_dir.mkdir(parents=True, exist_ok=True)

    if not stacking.probabilities.is_file():
        raise FileNotFoundError(f"Probabilities raster not found: {stacking.probabilities}")
    if not inputs.valid_mask.is_file():
        raise FileNotFoundError(f"Valid mask raster not found: {inputs.valid_mask}")
    if not inputs.features.is_file():
        raise FileNotFoundError(f"Features raster not found: {inputs.features}")

    # 1. 读取 CRF 科学参数 (优先配置，支持参数重载)
    post_cfg: dict[str, Any] = ctx.config.get("postprocess", {}).get("densecrf", {})
    unary_min_prob = float(kwargs.get("unary_min_prob", post_cfg.get("unary_min_prob", 1e-6)))
    iterations = int(kwargs.get("iterations", post_cfg.get("iterations", 5)))
    spatial_weight = float(kwargs.get("spatial_weight", post_cfg.get("spatial_weight", 3.0)))
    spatial_sigma_m = float(kwargs.get("spatial_sigma_m", post_cfg.get("spatial_sigma_m", 90.0)))
    bilateral_weight = float(kwargs.get("bilateral_weight", post_cfg.get("bilateral_weight", 5.0)))
    bilateral_spatial_sigma_m = float(
        kwargs.get("bilateral_spatial_sigma_m", post_cfg.get("bilateral_spatial_sigma_m", 240.0))
    )
    bilateral_spectral_sigma = float(
        kwargs.get("bilateral_spectral_sigma", post_cfg.get("bilateral_spectral_sigma", 0.10))
    )
    bilateral_bands = kwargs.get(
        "bilateral_bands", post_cfg.get("bilateral_bands", ["nir", "red", "green"])
    )

    # 启动性能测量
    tracemalloc.start()
    t_start = time.perf_counter()

    # 2. 读取有效掩膜栅格并收集有效像元索引
    with rasterio.open(inputs.valid_mask) as mask_src:
        mask_meta = mask_src.meta.copy()
        mask_arr = mask_src.read(1)

    valid_mask_bool = mask_arr == 1
    valid_rows, valid_cols = np.where(valid_mask_bool)
    n_valid = len(valid_rows)

    if n_valid == 0:
        tracemalloc.stop()
        raise ValueError("No valid pixels (valid_mask == 1) found in input mask.")

    # 3. 读取 4 波段后验概率栅格并构建一元势能 U = -log(max(P, eps))
    with rasterio.open(stacking.probabilities) as prob_src:
        if prob_src.count != len(CLASS_ORDER):
            raise ValueError(
                f"Probabilities raster band count {prob_src.count} != {len(CLASS_ORDER)}"
            )
        prob_arr = prob_src.read()  # shape (4, height, width)

    probs_valid = prob_arr[:, valid_rows, valid_cols].astype(np.float32)  # shape (4, n_valid)
    if (not np.isfinite(probs_valid).all() or np.any(probs_valid < 0)
            or not np.allclose(probs_valid.sum(axis=0), 1.0, atol=1e-4)):
        tracemalloc.stop()
        raise ValueError("有效掩膜内存在缺测或未归一化的四类概率，无法进行 DenseCRF 推断")
    # 概率越高，选该类的代价越小。两类概率接近时，空间和光谱信息更容易改变排序。
    unary_energy = -np.log(np.maximum(probs_valid, unary_min_prob)).astype(np.float32)

    # 4. 读取 22 维特征栅格中的双边参考通道 (NIR/Red/Green)
    with rasterio.open(inputs.features) as feat_src:
        descriptions = list(feat_src.descriptions) if feat_src.descriptions else []
        band_name_to_idx = {name.lower(): i + 1 for i, name in enumerate(descriptions) if name}
        if not band_name_to_idx:
            band_name_to_idx = {name.lower(): i + 1 for i, name in enumerate(FEATURE_NAMES)}

        indices = [band_name_to_idx[name.lower()] for name in bilateral_bands]
        spectral_values = [feat_src.read(index)[valid_rows, valid_cols] for index in indices]

    # 5. 构建空间核与双边核特征 (扣去网格原点投影米坐标)
    res_m = float(inputs.key.resolution_m)
    x_coords = (valid_cols * res_m).astype(np.float32)
    y_coords = (valid_rows * res_m).astype(np.float32)

    feats_spatial = np.vstack([
        x_coords / spatial_sigma_m,
        y_coords / spatial_sigma_m,
    ]).astype(np.float32)

    feats_bilateral = np.vstack([
        # 前两行约束空间距离，其余行按配置的波段顺序约束反射率差异。对应尺度越大，核对该维差异越宽容。
        x_coords / bilateral_spatial_sigma_m,
        y_coords / bilateral_spatial_sigma_m,
        *(channel / bilateral_spectral_sigma for channel in spectral_values),
    ]).astype(np.float32)

    # 6. DenseCRF 推断
    if _HAS_PYDENSECRF:
        d = dcrf.DenseCRF(n_valid, len(CLASS_ORDER))
        d.setUnaryEnergy(np.ascontiguousarray(unary_energy))
        if spatial_weight > 0.0:
            d.addPairwiseEnergy(np.ascontiguousarray(feats_spatial), compat=float(spatial_weight))
        if bilateral_weight > 0.0:
            d.addPairwiseEnergy(
                np.ascontiguousarray(feats_bilateral), compat=float(bilateral_weight)
            )
        q = d.inference(iterations)
        q_arr = np.array(q).reshape((len(CLASS_ORDER), n_valid))
        impl_name = "pydensecrf"
    else:
        crf = DenseCRF(n_valid, len(CLASS_ORDER))
        crf.setUnaryEnergy(unary_energy)
        if spatial_weight > 0.0:
            crf.addPairwiseEnergy(feats_spatial, compat=float(spatial_weight))
        if bilateral_weight > 0.0:
            crf.addPairwiseEnergy(feats_bilateral, compat=float(bilateral_weight))
        q_arr = crf.inference(iterations)
        impl_name = "numpy_mean_field"

    # 按类别顺序取最大后验概率对应的类别编码 (1..4)，并列时 argmax 优先选最小编码
    pred_classes = (np.argmax(q_arr, axis=0) + 1).astype(np.uint8)

    # 7. 写出最终分类图 final/lulc_{year}_{resolution_m}m.tif (Byte，NoData 0)
    out_map = np.zeros(mask_arr.shape, dtype=np.uint8)
    out_map[valid_rows, valid_cols] = pred_classes

    out_tif_path = target_dir / f"lulc_{inputs.key.year}_{inputs.key.resolution_m}m.tif"
    out_meta = mask_meta.copy()
    out_meta.update(
        count=1,
        dtype=rasterio.uint8,
        nodata=0,
    )
    with rasterio.open(out_tif_path, "w", **out_meta) as dst:
        dst.write(out_map, 1)
        dst.descriptions = [f"lulc_{inputs.key.year}_{inputs.key.resolution_m}m"]

    # 8. 测量并保存后处理资源与参数登记 postprocess.json
    elapsed_seconds = time.perf_counter() - t_start
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    peak_memory_mb = round(peak_bytes / (1024 * 1024), 2)

    postprocess_stats = {
        # implementation 记录实际参与推断的后端。elapsed_seconds 是本步骤用时。
        # peak_memory_mb 由 tracemalloc 获取，表示受其跟踪的 Python 分配峰值。
        # parameters 记录超参数，bilateral_bands 登记通道配置，按此顺序构建光谱核。
        "method": "densecrf",
        "implementation": impl_name,
        "year": int(inputs.key.year),
        "resolution_m": int(inputs.key.resolution_m),
        "valid_pixel_count": int(n_valid),
        "elapsed_seconds": round(elapsed_seconds, 4),
        "peak_memory_mb": peak_memory_mb,
        "parameters": {
            "unary_min_prob": unary_min_prob,
            "iterations": iterations,
            "spatial_weight": spatial_weight,
            "spatial_sigma_m": spatial_sigma_m,
            "bilateral_weight": bilateral_weight,
            "bilateral_spatial_sigma_m": bilateral_spatial_sigma_m,
            "bilateral_spectral_sigma": bilateral_spectral_sigma,
            "bilateral_bands": bilateral_bands,
        },
    }

    stats_path = target_dir / "postprocess.json"
    with open(stats_path, "w", encoding="utf-8") as f:
        json.dump(postprocess_stats, f, indent=2, ensure_ascii=False)

    return out_tif_path
