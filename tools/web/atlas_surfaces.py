"""图志三维曲面。一个格点一个实测聚合值，无效单元不参与网格面片。"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

# 这些设置同时用于网页与可复现论文图。
PALETTES = {
    # The neutral stop is 3 / 9 across the fixed −0.30 to +0.60 domain.
    "decline": ["#216989", "#409b9c", "#91ccbe", "#f0edd3", "#f7d09c",
                "#f0ad70", "#e68555", "#d9644e", "#982c48", "#68244a"],
    "vegetation": ["#61465b", "#b67664", "#dfa571", "#f3eac8", "#b1cdab", "#579483", "#14655f", "#103c45"],
    "joint": ["#203c5a", "#375978", "#555684", "#81507d", "#af5172", "#d56862", "#ef8852", "#ffb24a", "#ffe098"],
}


def grid_values(values, valid):
    return [[round(float(v), 6) if ok else None for v, ok in zip(line, mask)]
            for line, mask in zip(values, valid)]


def spatial_grid(ndvi: np.ndarray, scene: dict, block: int):
    """正北向上。裁去边缘不足一格的像元，不将它们计为无效样本。"""
    h, w = ndvi.shape[:2]
    xmin, ymin, xmax, ymax = scene["bounds"]
    if (xmax-xmin)/w != 30 or (ymax-ymin)/h != 30:
        raise ValueError("须使用30米网格")
    nx, ny = w // block, h // block
    col, row = (w % block)//2, (h % block)//2
    crop = ndvi[row:row+ny*block, col:col+nx*block]
    pairs = np.isfinite(crop).all(axis=2)
    counts = pairs.reshape(ny, block, nx, block).sum(axis=(1, 3))[::-1]
    valid = counts >= .7 * block**2
    sums = np.where(pairs[..., None], crop, 0).reshape(ny, block, nx, block, 2)
    sums = sums.sum(axis=(1, 3), dtype=np.float64)[::-1]
    means = np.divide(sums, counts[..., None], out=np.full_like(sums,np.nan), where=valid[..., None])
    x = xmin + (col + (.5+np.arange(nx))*block)*30
    y = ymax - (row + (.5+np.arange(ny))*block)*30
    return {
        "kind": "spatial", "resolution": block*30,
        "x": np.round(x/1000, 4).tolist(), "y": np.round(y[::-1]/1000, 4).tolist(),
        "fields": {"decline": grid_values(means[..., 0]-means[..., 1], valid),
                   "early": grid_values(means[..., 0], valid), "late": grid_values(means[..., 1], valid)},
        "n": counts.tolist(), "population": int(counts[valid].sum()),
        "outside": int(np.isfinite(ndvi).all(axis=2).sum() - counts.sum()),
        "insufficient": int(counts[~valid].sum()), "cells": int(valid.sum()), "block": block,
        "start": [col, row], "ratio": .7,
    }


def joint_grid(pair: np.ndarray, step: float):
    """固定分箱，标明缩放范围。真实的零频单元和没有观测的地理格网有不同语义。"""
    x = np.linspace(0,.80,round(.80/step)+1)
    y = np.linspace(-.1,.90,round(1/step)+1)
    hist, _, _ = np.histogram2d(*pair.T, bins=(x,y))
    z = hist.T.astype("int64")
    return {
        "kind":"joint", "resolution":step, "x":np.round(x[:-1]+step/2,5).tolist(),
        "y":np.round(y[:-1]+step/2,5).tolist(), "fields":{"joint":z.tolist()},
        "population":int(z.sum()), "outside":int(len(pair)-z.sum()), "cells":int((z>0).sum()),
    }


def write_surfaces(ndvi, pair, scene, directory: Path):
    grids = {}
    for block in (15,20,30):
        data = spatial_grid(ndvi, scene, block)
        grids[f"spatial-{data['resolution']}"] = data
    for step in (.01,.02,.025):
        data = joint_grid(pair,step)
        grids[f"joint-{round(data['resolution'] * 1000)}"] = data
    for name, data in grids.items():
        (directory / f"{name}.json").write_text(
            json.dumps(data,separators=(",",":"), allow_nan=False), encoding="utf-8")
    return grids
