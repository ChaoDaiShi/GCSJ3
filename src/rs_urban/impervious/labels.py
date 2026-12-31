"""按多份地表产品的一致性选择弱标签，并把人工评价区域与训练区域分开。"""

import numpy as np
from scipy import ndimage as ndi


def consensus(sources, impervious_fraction=None, esa_coverage=None, purity=0.8):
    """仅在所有来源都支持同一类别时赋值，返回标签和该处的最高票数。
    WorldCover 先根据有效覆盖率和纯度转成一票。任何一票未知或存在分歧，
    标签都保留为 0，避免把待判位置当成负样本。
    """
    layers = list(sources)
    if impervious_fraction is not None:
        esa = np.where(impervious_fraction >= purity, 1,
                       np.where(impervious_fraction <= 1 - purity, 2, 0))
        layers.append(np.where(esa_coverage >= 0.99, esa, 0))
    stack = np.stack(layers)
    n_imp, n_other = (stack == 1).sum(axis=0), (stack == 2).sum(axis=0)
    # 只有全票才形成弱标签。两票同意且另一票缺测时也记为未知。
    labels = np.where(n_imp == len(layers), 1,
                      np.where(n_other == len(layers), 2, 0)).astype("uint8")
    return labels, np.maximum(n_imp, n_other).astype("uint8")


def split_blocks(study, size, guard, seed, holdout_fraction=0.25):
    """随机抽取整块作留出区，在外围留出缓冲带后返回块号、留出区与可训练区。"""
    rows, cols = np.indices(study.shape)
    blocks = (rows // size) * (1 + cols.max() // size) + cols // size
    ids = np.unique(blocks[study])
    selected = np.random.default_rng(seed).choice(
        ids, max(1, round(holdout_fraction * len(ids))), replace=False)
    all_reserved = np.isin(blocks, selected)
    reserve = ndi.binary_dilation(all_reserved, iterations=guard) if guard else all_reserved
    return blocks, study & all_reserved, study & ~reserve


def sample_patches(labels, eligible, cap, seed, spacing=3):
    """先确定同类连通斑块，再从其内部抽点。块内限制最小间隔和数量，保留原斑块编号。"""
    rng = np.random.default_rng(seed)
    picked = []
    offset = 0
    for code in (1, 2):
        components, n = ndi.label(labels == code)
        # 从原斑块向内收缩一格后取点，减少边缘混合像元进入训练样本的机会。
        interior = ndi.binary_erosion(labels == code, structure=np.ones((3, 3)))
        for patch, region in enumerate(ndi.find_objects(components), 1):
            mask = (components[region] == patch) & interior[region] & eligible[region]
            coords = np.argwhere(mask)
            if not len(coords):
                continue
            chosen = []
            for r, c in coords[rng.permutation(len(coords))]:
                if all(max(abs(r - rr), abs(c - cc)) >= spacing for rr, cc in chosen):
                    chosen.append((r, c))
                    picked.append((r + region[0].start, c + region[1].start, offset + patch))
                    if len(chosen) == cap:
                        break
        offset += n
    return picked


def sample_strata(strata, eligible, blocks, per_stratum, seed):
    """在允许区域内按分层编号抽取点位，同时保留空间块和栅格行列信息。"""
    rng = np.random.default_rng(seed)
    rows = []
    for code in np.unique(strata[eligible]):
        coords = np.argwhere(eligible & (strata == code))
        count = min(per_stratum, len(coords))
        for r, c in coords[rng.choice(len(coords), size=count, replace=False)]:
            rows.append((r, c, int(blocks[r, c]), int(code), len(coords), count))
    return rows
