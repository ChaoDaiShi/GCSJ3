"""只用训练区弱标签做空间折外诊断，留出盲判点始终独立。"""

import numpy as np
import pandas as pd
from sklearn.model_selection import StratifiedGroupKFold

from .models import AGREEMENT_MEMBERS, agreement_map, fit_model, scores


def training_review_order(candidates, split, score_vectors, year):
    """只排序尚未判读的训练区点；每个空间块先取一处，再取下一轮。"""
    r, c = candidates.row.to_numpy(int), candidates.col.to_numpy(int)
    if not (split[r, c] == 1).all():
        raise ValueError("训练复核队列只能包含冻结训练区的候选点")
    scores_at_points = np.stack(score_vectors)
    table = candidates[["point_id", "block_id", "x_m", "y_m", f"image_{year}"]].copy()
    table["year"] = year
    table = table.rename(columns={f"image_{year}": "image_date"})
    # 优先看模型间分数差大的点，其次看接近二元边界的点。交给判读者的表仅含定位信息。
    table["spread"] = np.ptp(scores_at_points, axis=0)
    table["margin"] = np.abs(scores_at_points - .5).min(axis=0)
    pending = candidates[f"ref_{year}"].isna() & (scores_at_points >= 0).all(axis=0)
    table = table.loc[pending].sort_values(["spread", "margin", "point_id"], ascending=[False, True, True])
    table["round"] = table.groupby("block_id").cumcount()
    table = table.sort_values(["round", "spread", "margin", "point_id"], ascending=[True, False, True, True])
    table.insert(0, "visit_order", np.arange(1, len(table) + 1))
    return table.drop(columns=["spread", "margin", "round"])


def spatial_folds(labels, blocks, patches, seed):
    """每个空间块整块验证，同时移除跨越验证块边界的同源斑块。"""
    splitter = StratifiedGroupKFold(4, shuffle=True, random_state=seed)
    for train, test in splitter.split(np.zeros(len(labels)), labels, blocks):
        train = train[~np.isin(patches[train], patches[test])]
        yield train, test


def weak_diagnostics(weak, basic, enriched, year, seed, certainty):
    """四种方法使用同一批验证点；折外明细可追溯到每个空间块和斑块。"""
    labels = weak.label_code.to_numpy()
    blocks = weak.block_id.to_numpy()
    patches = weak.patch_id.to_numpy()
    sample = (weak.row.to_numpy(), weak.col.to_numpy())
    base, context = basic[sample], enriched[sample]
    methods = (
        ("A_rf_spectral", "rf", base, False),
        ("B2_rf_context", "rf", context, False),
        ("C_xgboost_context", "xgboost", context, False),
        ("D_rf_patch_context", "rf", context, True),
    )
    predictions = []
    for fold, (train, test) in enumerate(spatial_folds(labels, blocks, patches, seed)):
        if len(np.unique(labels[train])) < 2:
            raise ValueError(f"{year} 第 {fold} 折的训练区缺少一个类别，无法比较四种方法")
        for name, algorithm, x, balanced in methods:
            model = fit_model(algorithm, x[train], labels[train], seed,
                              patches[train] if balanced else None)
            prob = model.predict_proba(x[test])[:, 1].astype("float32")
            hard = np.where(prob >= .5, 1, 2)
            published = np.where((prob > 1-certainty) & (prob < certainty), 3, hard)
            predictions.append(pd.DataFrame(dict(
                year=year, method=name, fold=fold, point_id=weak.point_id.to_numpy()[test],
                block_id=blocks[test], patch_id=patches[test], label=labels[test],
                train_n=len(train), score=prob, hard=hard, published=published)))
    point_table = pd.concat(predictions, ignore_index=True)
    summary = []
    for name, group in point_table.groupby("method", sort=False):
        for decision in ("hard", "published"):
            summary.append(dict(year=year, method=name, decision=decision,
                                patches=int(group.patch_id.nunique()), blocks=int(group.block_id.nunique()),
                                **scores(group.label.to_numpy(), group[decision].to_numpy())))
    votes = point_table.pivot(index="point_id", columns="method", values="published")
    by_id = weak.set_index("point_id").loc[votes.index]
    consensus = agreement_map([votes[name].to_numpy() for name in AGREEMENT_MEMBERS])
    summary.append(dict(year=year, method="E_agreement", decision="published",
                        patches=int(by_id.patch_id.nunique()), blocks=int(by_id.block_id.nunique()),
                        **scores(by_id.label_code.to_numpy(), consensus)))
    return point_table, summary
