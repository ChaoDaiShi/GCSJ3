"""在有效像元上融合对象概率与空间、光谱信息，输出四类土地覆盖栅格。"""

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

try:
    import pydensecrf.densecrf as dcrf  # type: ignore

    _HAS_PYDENSECRF = True
except ImportError:
    dcrf = None  # type: ignore
    _HAS_PYDENSECRF = False


class DenseCRF:
    """以矩阵运算实现条件随机场的均值场更新。
    节点数不超过 4,000 时保留完整高斯核。更大网格按核分别检索近邻，
    只累加满足距离条件的候选。该近似与外部扩展的数值结果可能不同。
    """

    def __init__(self, n_nodes: int, n_classes: int) -> None:
        """指定有效像元总数和每个像元可选的类别数。"""
        self.n_nodes = int(n_nodes)
        self.n_classes = int(n_classes)
        self.unary: np.ndarray | None = None
        self.pairwise: list[tuple[np.ndarray, float]] = []

    def setUnaryEnergy(self, unary: np.ndarray) -> None:
        """设置形状为（类别数，节点数）的一元代价，每列只描述一个有效像元。"""
        unary_arr = np.ascontiguousarray(unary, dtype=np.float32)
        if unary_arr.shape != (self.n_classes, self.n_nodes):
            raise ValueError(
                f"Unary shape {unary_arr.shape} does not match (n_classes={self.n_classes}, n_nodes={self.n_nodes})"
            )
        self.unary = unary_arr

    def addPairwiseEnergy(self, feats: np.ndarray, compat: float = 1.0) -> None:
        """登记一个核的特征矩阵和作用强度，特征的每一列与一元代价的同列对应。"""
        feats_arr = np.ascontiguousarray(feats, dtype=np.float32)
        if feats_arr.shape[1] != self.n_nodes:
            raise ValueError(
                f"Feats node count {feats_arr.shape[1]} does not match n_nodes {self.n_nodes}"
            )
        self.pairwise.append((feats_arr, float(compat)))

    def inference(self, n_iter: int = 5) -> np.ndarray:
        """从一元代价初始化类别分布，交替汇总邻居信息和更新各列概率。
        同一轮中所有节点读取上一轮的分布。返回类别在前、节点在后的概率矩阵，
        每列归一化为 1。调用前须通过 setUnaryEnergy 设置初始代价。
        """
        if self.unary is None:
            raise ValueError("Unary energy must be set before running inference.")

        # 先把原始代价转换成各类初始概率。减去列最大值可保持概率比例并避免指数溢出。
        neg_u = -self.unary
        neg_u -= np.max(neg_u, axis=0, keepdims=True)
        q = np.exp(neg_u)
        q /= np.sum(q, axis=0, keepdims=True)

        active_pairwise = [(f, w) for f, w in self.pairwise if w != 0.0]
        if not active_pairwise or n_iter <= 0:
            return q

        n = self.n_nodes
        c = self.n_classes

        # 核只依赖位置和光谱，预计算一次即可在全部迭代轮次复用。
        dense_kernels: list[tuple[np.ndarray, float]] = []
        sparse_kernels: list[tuple[np.ndarray, np.ndarray, float]] = []
        for feats, compat in active_pairwise:
            if n <= 4000:
                diff = feats[:, :, None] - feats[:, None, :]
                dist_sq = np.sum(diff**2, axis=0)
                dense_kernels.append((np.exp(-0.5 * dist_sq), compat))
            else:
                from scipy.spatial import cKDTree
                neighbours = min(48, n - 1)
                # 两个核各自按归一化距离建树。位置近的像元未必也是光谱近邻。
                tree = cKDTree(feats.T.astype(np.float64))
                distances, indices = tree.query(feats.T, k=neighbours, workers=-1)
                distances = distances.astype(np.float32)
                # 先选出最近的 48 个候选（含自身），再把归一化距离大于 3 的贡献置零。
                weights = np.exp(-0.5 * distances**2)
                weights[distances > 3.0] = 0.0
                sparse_kernels.append((indices.astype(np.int32), weights, compat))

        for _ in range(n_iter):
            total_message = np.zeros((c, n), dtype=np.float32)
            q_t = q.T.astype(np.float32)

            for kernel, compat in dense_kernels:
                total_message += compat * (kernel @ q_t - q_t).T
            for indices, weights, compat in sparse_kernels:
                msg = np.empty((n, c), dtype=np.float32)
                # 分批只限制临时数组大小，候选邻居仍可来自整个有效域。
                block = 100_000
                for start_idx in range(0, n, block):
                    end_idx = min(start_idx + block, n)
                    qn = q_t[indices[start_idx:end_idx]]
                    # 沿邻居轴对四类概率分别求加权和，再减去自身距离为零时贡献的概率。
                    msg[start_idx:end_idx] = (
                        np.einsum('bk,bkc->bc', weights[start_idx:end_idx], qn) - q_t[start_idx:end_idx]
                    )
                total_message += compat * msg.T

            # 用各核汇总的邻居支持度调整原始分数，经 softmax 得到下一轮概率。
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
    """读取按地类排列的四个概率波段，把有效像元展开为节点，完成推理后还原地图。
    空间核使用米制坐标，双边核另加入配置指定的光谱通道。结果以 1 至 4
    编码地类，无效区写 0。返回分类图位置，实际推理实现记入 postprocess.json。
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

    tracemalloc.start()
    t_start = time.perf_counter()

    with rasterio.open(inputs.valid_mask) as mask_src:
        mask_meta = mask_src.meta.copy()
        mask_arr = mask_src.read(1)

    valid_mask_bool = mask_arr == 1
    valid_rows, valid_cols = np.where(valid_mask_bool)
    n_valid = len(valid_rows)

    if n_valid == 0:
        tracemalloc.stop()
        raise ValueError("No valid pixels (valid_mask == 1) found in input mask.")

    with rasterio.open(stacking.probabilities) as prob_src:
        if prob_src.count != len(CLASS_ORDER):
            raise ValueError(
                f"Probabilities raster band count {prob_src.count} != {len(CLASS_ORDER)}"
            )
        prob_arr = prob_src.read()

    probs_valid = prob_arr[:, valid_rows, valid_cols].astype(np.float32)
    if (not np.isfinite(probs_valid).all() or np.any(probs_valid < 0)
            or not np.allclose(probs_valid.sum(axis=0), 1.0, atol=1e-4)):
        tracemalloc.stop()
        raise ValueError("有效掩膜内存在缺测或未归一化的四类概率，无法进行 DenseCRF 推断")
    # 负对数把高概率转成低代价，概率下限避免对零取对数。
    unary_energy = -np.log(np.maximum(probs_valid, unary_min_prob)).astype(np.float32)

    with rasterio.open(inputs.features) as feat_src:
        descriptions = list(feat_src.descriptions) if feat_src.descriptions else []
        band_name_to_idx = {name.lower(): i + 1 for i, name in enumerate(descriptions) if name}
        if not band_name_to_idx:
            band_name_to_idx = {name.lower(): i + 1 for i, name in enumerate(FEATURE_NAMES)}

        indices = [band_name_to_idx[name.lower()] for name in bilateral_bands]
        spectral_values = [feat_src.read(index)[valid_rows, valid_cols] for index in indices]

    # 将像元间隔换为米。空间核只比较位置，双边核还比较各波段的反射率。
    res_m = float(inputs.key.resolution_m)
    x_coords = (valid_cols * res_m).astype(np.float32)
    y_coords = (valid_rows * res_m).astype(np.float32)

    feats_spatial = np.vstack([
        x_coords / spatial_sigma_m,
        y_coords / spatial_sigma_m,
    ]).astype(np.float32)

    # 先按空间尺度缩放坐标，再按光谱尺度缩放反射率。波段差异越大，双边平滑越弱。
    feats_bilateral = np.vstack([
        x_coords / bilateral_spatial_sigma_m,
        y_coords / bilateral_spatial_sigma_m,
        *(channel / bilateral_spectral_sigma for channel in spectral_values),
    ]).astype(np.float32)

    if _HAS_PYDENSECRF:
        # 扩展库有自己的推理过程，上面的节点数和近邻上限只用于 NumPy 实现。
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

    pred_classes = (np.argmax(q_arr, axis=0) + 1).astype(np.uint8)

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

    elapsed_seconds = time.perf_counter() - t_start
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    peak_memory_mb = round(peak_bytes / (1024 * 1024), 2)

    postprocess_stats = {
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
