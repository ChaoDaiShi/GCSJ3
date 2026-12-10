"""从地图共识筛出弱标签，并冻结人工判读空间框架。"""

import numpy as np
from scipy import ndimage as ndi


def consensus(sources, impervious_fraction=None, esa_coverage=None, purity=0.8):
    """源图已统一为 1=不透水、2=非不透水、0=未知。ESA 用面积占比投票。"""
    layers = list(sources)
    if impervious_fraction is not None:
        esa = np.where(impervious_fraction >= purity, 1,
                       np.where(impervious_fraction <= 1 - purity, 2, 0))
        layers.append(np.where(esa_coverage >= 0.99, esa, 0))
    stack = np.stack(layers)
    n_imp, n_other = (stack == 1).sum(axis=0), (stack == 2).sum(axis=0)
    labels = np.where(n_imp == len(layers), 1,
                      np.where(n_other == len(layers), 2, 0)).astype("uint8")
    return labels, np.maximum(n_imp, n_other).astype("uint8")


def split_blocks(study, size, guard, seed, holdout_fraction=0.25):
    """以整块为单位固定留出；相邻训练区边缘再退让 guard 个像元。"""
    rows, cols = np.indices(study.shape)
    blocks = (rows // size) * (1 + cols.max() // size) + cols // size
    ids = np.unique(blocks[study])
    selected = np.random.default_rng(seed).choice(
        ids, max(1, round(holdout_fraction * len(ids))), replace=False)
    all_reserved = np.isin(blocks, selected)
    reserve = ndi.binary_dilation(all_reserved, iterations=guard) if guard else all_reserved
    return blocks, study & all_reserved, study & ~reserve


def sample_patches(labels, eligible, cap, seed, spacing=3):
    """按原共识斑块限制贡献。先找内部，再从可用位置稀疏抽样。"""
    rng = np.random.default_rng(seed)
    picked = []
    offset = 0
    for code in (1, 2):
        components, n = ndi.label(labels == code)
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
    """每层在冻结区等概率抽样；记录样本设计可复算所需的层大小。"""
    rng = np.random.default_rng(seed)
    rows = []
    for code in np.unique(strata[eligible]):
        coords = np.argwhere(eligible & (strata == code))
        count = min(per_stratum, len(coords))
        for r, c in coords[rng.choice(len(coords), size=count, replace=False)]:
            rows.append((r, c, int(blocks[r, c]), int(code), len(coords), count))
    return rows
