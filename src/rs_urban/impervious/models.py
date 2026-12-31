"""利用光谱和邻域特征估计不透水面分数，区分明确分类、待判和缺测。"""

import numpy as np
from scipy.ndimage import uniform_filter
from sklearn.ensemble import RandomForestClassifier

from rs_urban.classify import SINGLE_MODELS, fit_single_model

SPECTRAL = ("blue", "green", "red", "nir", "swir1", "swir2")
BASE_FEATURES = (*SPECTRAL, "ndvi", "mndwi", "ndbi", "bsi")
CONTEXT_FEATURES = (*BASE_FEATURES, *(f"{b}_mean3" for b in SPECTRAL), "nir_std3")
# 共识只取这三个固定成员，增加独立对照模型不会改变共识图。
AGREEMENT_MEMBERS = ("A_rf_spectral", "B2_rf_context", "C_xgboost_context")
# 各方案共享 17 列邻域输入。B2 和 D 都用 RF，训练时由工作流决定是否按斑块加权。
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
    """合并已应用拒判阈值的地图。类别冲突记 3，缺测记 0，区外优先标记 255。"""
    layers = np.stack(maps)
    first = layers[0]
    result = np.where((layers == first).all(axis=0), first, 3)
    result[(layers == 0).any(axis=0)] = 0
    result[(layers == 255).any(axis=0)] = 255
    return result.astype("uint8")


def predictors(sr, qa_valid):
    """从六波段反射率和质量掩膜构建两种像元输入。
    返回末轴为 10 列的基础特征、17 列的邻域特征及二者共用的有效区。
    3×3 窗口的均值与方差只统计有有效观测的邻居。
    """
    blue, green, red, nir, swir1, _ = sr
    qa_valid = qa_valid & np.isfinite(sr).all(axis=0)
    valid = qa_valid.copy()

    def ratio(num, den):
        """仅在分母可用时做除法，并把不可计算的位置从共同有效区移除。"""
        ok = np.isfinite(den) & (np.abs(den) > 1e-7)
        valid[:] &= ok
        return np.divide(num, den, out=np.zeros_like(num), where=ok)

    # 六个反射率波段后依次放入 NDVI、MNDWI、NDBI、BSI，共十列。
    basic = np.stack([*sr, ratio(nir-red, nir+red), ratio(green-swir1, green+swir1),
                      ratio(swir1-nir, swir1+nir),
                      ratio(swir1+red-nir-blue, swir1+red+nir+blue)], axis=-1)
    fraction = uniform_filter(qa_valid.astype("float64"), size=3, mode="constant")
    means = [np.divide(uniform_filter(np.where(qa_valid, b, 0).astype("float64"),
                                     size=3, mode="constant"),
                       fraction, out=np.zeros_like(fraction), where=fraction > 0)
             for b in sr]
    # 窗口内用有效邻居比例修正零填充，近红外方差由二阶矩减均值平方得到。
    sq = uniform_filter(np.where(qa_valid, nir.astype("float64") ** 2, 0),
                        size=3, mode="constant")
    second = np.divide(sq, fraction, out=np.zeros_like(sq), where=fraction > 0)
    std = np.sqrt(np.maximum(second - means[3] ** 2, 0))
    return basic, np.dstack([basic, *means, std]).astype("float32"), valid


def patch_weights(codes, patches):
    """两类平分总权重，每类内各斑块等权，最后把斑块份额均分给它包含的样本。"""
    weights = np.empty(len(codes), dtype="float64")
    classes = np.unique(codes)
    for code in classes:
        selected = codes == code
        _, membership, counts = np.unique(patches[selected], return_inverse=True, return_counts=True)
        weights[selected] = len(codes) / (len(classes) * len(counts) * counts[membership])
    return weights


def fit_model(algorithm, matrix, codes, seed, patches=None):
    """将地图中的不透水面编码 1 转为正例，其他训练标签转为负例并拟合指定模型。
    matrix 每行对应一个已标注像元。传入 patches 时，树模型可按斑块分配权重。
    共享的四个单模型使用各自的训练规则，返回值均可计算正类分数。
    """
    # 将正类保留为 1，其他地表从 2 转为 0。预测概率的第二列由此对应不透水面。
    y = (codes == 1).astype("uint8")
    counts = np.bincount(y, minlength=2)
    if not counts.all():
        raise ValueError("模型训练需要同时具备两类标签")
    if algorithm in SINGLE_MODELS:
        return fit_single_model(algorithm, matrix, y, seed)
    if algorithm == "rf":
        # 随机森林用多棵重采样树平均类别分数。叶节点至少含两个样本。
        model = RandomForestClassifier(n_estimators=240, min_samples_leaf=2,
                                       n_jobs=4, random_state=seed)
    elif algorithm == "xgboost":
        from xgboost import XGBClassifier

        # XGBoost 逐轮修正当前得分，用直方图寻找切分点，学习率决定每轮更新幅度。
        model = XGBClassifier(n_estimators=240, max_depth=4, learning_rate=0.06,
                              tree_method="hist", n_jobs=4, random_state=seed)
    else:
        raise ValueError(f"未知分类器：{algorithm}")
    # 默认两类平分总权重；传入斑块号后，样本多的斑块也只占同类斑块的一份。
    weights = len(y) / (2 * counts[y]) if patches is None else patch_weights(codes, patches)
    return model.fit(matrix, y, sample_weight=weights)


def predict(model, matrix, valid, study, certainty):
    """逐批读取有效像元，返回强制判别图、允许待判的分类图和正类分数。
    分数为模型输出，未经独立概率校准。区内缺测与区外分别使用 0 和 255，
    不应将二者统计为其他地表。
    """
    scores = np.full(valid.shape, -9999, dtype="float32")
    coords = np.flatnonzero(valid)
    flat = matrix.reshape(-1, matrix.shape[-1])
    for ids in np.array_split(coords, max(1, len(coords) // 40000 + 1)):
        if len(ids):
            scores.flat[ids] = model.predict_proba(flat[ids])[:, 1]
    # 强制分类以 0.5 分界，出图时只将两个置信阈值之间的有效位置改为待判。
    hard = np.where(valid, np.where(scores >= 0.5, 1, 2), np.where(study, 0, 255))
    quality = np.where(valid & (scores > 1-certainty) & (scores < certainty), 3, hard)
    return hard.astype("uint8"), quality.astype("uint8"), scores


def change_codes(first, last):
    """把两期类别对转换为稳定其他、新增、减少和持续不透水四种状态，另标待判及缺测。"""
    known = np.isin(first, [1, 2]) & np.isin(last, [1, 2])
    out = np.where(known, 1 + 2 * (first == 1) + (last == 1), 0)
    out[(first != 0) & (last != 0) & ((first == 3) | (last == 3))] = 5
    out[(first == 255) | (last == 255)] = 255
    return out.astype("uint8")


def scores(y, predicted):
    """只在可判位置统计正类误报和漏报，同时报告覆盖率与未判数量。"""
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
