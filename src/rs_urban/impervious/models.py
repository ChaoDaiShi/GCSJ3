"""不透水面模型的统一反射率入口、评分与变化编码。"""

import numpy as np
from scipy.ndimage import uniform_filter
from sklearn.ensemble import RandomForestClassifier

from rs_urban.classify import SINGLE_MODELS, fit_single_model

SPECTRAL = ("blue", "green", "red", "nir", "swir1", "swir2")
BASE_FEATURES = (*SPECTRAL, "ndvi", "mndwi", "ndbi", "bsi")
CONTEXT_FEATURES = (*BASE_FEATURES, *(f"{b}_mean3" for b in SPECTRAL), "nir_std3")
AGREEMENT_MEMBERS = ("A_rf_spectral", "B2_rf_context", "C_xgboost_context")
# 折外验证和整景预测使用同一组邻域模型。三模型共识单独固定，便于跨批次复核。
CONTEXT_MODELS = {
    "G_mlp_context": "mlp",
    "H_knn_context": "knn",
    "I_logistic_context": "logistic",
    "B2_rf_context": "rf",
    "C_xgboost_context": "xgboost",
    "D_rf_patch_context": "rf",
    "F_extra_trees_context": "extra_trees",
}


def agreement_map(maps):
    """三张已拒判的分类图一致才赋类。缺测优先于分歧，区外沿用 255。"""
    layers = np.stack(maps)
    first = layers[0]
    result = np.where((layers == first).all(axis=0), first, 3)
    result[(layers == 0).any(axis=0)] = 0
    result[(layers == 255).any(axis=0)] = 255
    return result.astype("uint8")


def predictors(sr, qa_valid):
    """指数只读标准六波段；3×3 统计的和、平方和及分母均排除无效像元。"""
    blue, green, red, nir, swir1, _ = sr
    qa_valid = qa_valid & np.isfinite(sr).all(axis=0)
    valid = qa_valid.copy()

    def ratio(num, den):
        ok = np.isfinite(den) & (np.abs(den) > 1e-7)
        valid[:] &= ok
        return np.divide(num, den, out=np.zeros_like(num), where=ok)

    basic = np.stack([*sr, ratio(nir-red, nir+red), ratio(green-swir1, green+swir1),
                      ratio(swir1-nir, swir1+nir),
                      ratio(swir1+red-nir-blue, swir1+red+nir+blue)], axis=-1)
    # 窗口均值除以有效比例，相当于只对有效邻居求平均，避免边缘补零拉低反射率。
    fraction = uniform_filter(qa_valid.astype("float64"), size=3, mode="constant")
    means = [np.divide(uniform_filter(np.where(qa_valid, b, 0).astype("float64"),
                                     size=3, mode="constant"),
                       fraction, out=np.zeros_like(fraction), where=fraction > 0)
             for b in sr]
    sq = uniform_filter(np.where(qa_valid, nir.astype("float64") ** 2, 0),
                        size=3, mode="constant")
    second = np.divide(sq, fraction, out=np.zeros_like(sq), where=fraction > 0)
    # 由 E[X²] − E[X]² 求近红外方差。6 波段、4 指数、6 均值和 1 标准差共 17 维。
    std = np.sqrt(np.maximum(second - means[3] ** 2, 0))
    return basic, np.dstack([basic, *means, std]).astype("float32"), valid


def patch_weights(codes, patches):
    """在类别内平分各斑块的权重，再在斑块内平分到像元；两类总权重相同。"""
    weights = np.empty(len(codes), dtype="float64")
    classes = np.unique(codes)
    for code in classes:
        selected = codes == code
        _, membership, counts = np.unique(patches[selected], return_inverse=True, return_counts=True)
        weights[selected] = len(codes) / (len(classes) * len(counts) * counts[membership])
    return weights


def fit_model(algorithm, matrix, codes, seed, patches=None):
    """以不透水为正例。KNN 按特征距离投票，D 做斑块等权，其他模型按类别平衡。"""
    # 地图编码 1、2 映射为训练标签 1、0，因此 predict_proba 的第 2 列对应不透水面。
    y = (codes == 1).astype("uint8")
    counts = np.bincount(y, minlength=2)
    if not counts.all():
        raise ValueError("模型训练需要同时具备两类标签")
    if algorithm in SINGLE_MODELS:
        return fit_single_model(algorithm, matrix, y, seed)
    if algorithm == "rf":
        model = RandomForestClassifier(n_estimators=240, min_samples_leaf=2,
                                       n_jobs=4, random_state=seed)
    elif algorithm == "xgboost":
        from xgboost import XGBClassifier

        # 提升树逐轮拟合当前损失的梯度信息，learning_rate 缩小每轮对模型分数的更新。
        model = XGBClassifier(n_estimators=240, max_depth=4, learning_rate=0.06,
                              tree_method="hist", n_jobs=4, random_state=seed)
    else:
        raise ValueError(f"未知分类器：{algorithm}")
    weights = len(y) / (2 * counts[y]) if patches is None else patch_weights(codes, patches)
    return model.fit(matrix, y, sample_weight=weights)


def predict(model, matrix, valid, study, certainty):
    """同时保留硬判图和有拒判的地图；模型分数不解释为校准概率。"""
    scores = np.full(valid.shape, -9999, dtype="float32")
    coords = np.flatnonzero(valid)
    flat = matrix.reshape(-1, matrix.shape[-1])
    for ids in np.array_split(coords, max(1, len(coords) // 40000 + 1)):
        if len(ids):
            scores.flat[ids] = model.predict_proba(flat[ids])[:, 1]
    hard = np.where(valid, np.where(scores >= 0.5, 1, 2), np.where(study, 0, 255))
    # 仅开区间内的有效像元记为 3（不确定），等于任一阈值时保留硬分类。
    quality = np.where(valid & (scores > 1-certainty) & (scores < certainty), 3, hard)
    return hard.astype("uint8"), quality.astype("uint8"), scores


def change_codes(first, last):
    """1 稳定非不透水，2 新增，3 减少，4 持续；5 拒判，0 缺测，255 区外。"""
    known = np.isin(first, [1, 2]) & np.isin(last, [1, 2])
    out = np.where(known, 1 + 2 * (first == 1) + (last == 1), 0)
    out[(first != 0) & (last != 0) & ((first == 3) | (last == 3))] = 5
    out[(first == 255) | (last == 255)] = 255
    return out.astype("uint8")


def scores(y, predicted):
    """不给未见类别补分；缺测或拒判记为未覆盖，另报共同有效样本数。"""
    valid = np.isin(predicted, (1, 2))
    y1, p1 = y[valid] == 1, predicted[valid] == 1
    tp, fp = int((y1 & p1).sum()), int((~y1 & p1).sum())
    fn, tn = int((y1 & ~p1).sum()), int((~y1 & ~p1).sum())
    return dict(n=int(len(y)), scored=int(valid.sum()), tp=tp, fp=fp, fn=fn, tn=tn,
                uncertain=int((predicted == 3).sum()), missing=int(np.isin(predicted, [0, 255]).sum()),
                coverage=float(valid.mean()) if len(y) else None,
                precision=tp/(tp+fp) if tp+fp else None,
                recall=tp/(tp+fn) if tp+fn else None,
                f1=2*tp/(2*tp+fp+fn) if 2*tp+fp+fn else None)
