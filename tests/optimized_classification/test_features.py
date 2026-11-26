"""Independent numerical checks for the partial spectral/texture handoff."""

import json

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin

from rs_urban.optimized_classification.features import (
    PARTIAL_FEATURE_NAMES,
    build_partial_features,
    local_nir_features,
)


def reference_window(nir, valid, row, col):
    """Small explicit GLCM oracle, separate from the compiled implementation."""
    h, w = nir.shape
    top, bottom = max(0, row - 2), min(h, row + 3)
    left, right = max(0, col - 2), min(w, col + 3)
    q = np.minimum((np.clip(nir, 0, 1) * 16).astype(int), 15)
    props = []
    for dr, dc in [(0, 1), (1, 1), (1, 0), (1, -1)]:
        counts = np.zeros((16, 16), dtype=float)
        for r in range(top, bottom):
            for c in range(left, right):
                rr, cc = r + dr, c + dc
                if top <= rr < bottom and left <= cc < right and valid[r, c] and valid[rr, cc]:
                    counts[q[r, c], q[rr, cc]] += 1
                    counts[q[rr, cc], q[r, c]] += 1
        if not counts.sum():
            continue
        p = counts / counts.sum()
        i, j = np.indices(p.shape)
        mean = np.sum(i * p)
        props.append([
            np.sum(p * (i - j) ** 2),
            np.sum(p * (i - mean) ** 2),
            -np.sum(p[p > 0] * np.log2(p[p > 0])),
        ])
    values = nir[top:bottom, left:right][valid[top:bottom, left:right]]
    return np.r_[np.mean(props, axis=0), values.mean(), values.std()]


def test_constant_and_checkerboard_exact_values():
    nir = np.full((5, 5), 0.2, dtype=np.float32)
    valid = np.ones_like(nir, dtype=bool)
    result = local_nir_features(nir, valid)
    np.testing.assert_allclose(result[:, 2, 2], [0, 0, 0, 0.2, 0], atol=1e-7)
    checker = (np.indices((5, 5)).sum(axis=0) % 2).astype(np.float32)
    result = local_nir_features(checker, valid)
    np.testing.assert_allclose(result[:, 2, 2], [112.5, 56.25, 1, 0.48, np.sqrt(0.2496)], rtol=1e-6)


def test_masked_pairs_direction_average_and_isolated_pixel():
    nir = np.zeros((5, 5), dtype=np.float32)
    nir[2, 3] = 1
    valid = np.zeros((5, 5), dtype=bool)
    valid[2, 2:4] = True
    result = local_nir_features(nir, valid)
    np.testing.assert_allclose(result[:, 2, 2], [225, 56.25, 1, 0.5, 0.5])
    assert np.all(result[:, 0, 0] == -9999)
    valid[2, 3] = False
    result = local_nir_features(nir, valid)
    assert np.all(result[:3, 2, 2] == -9999)


def test_random_masked_windows_match_explicit_reference():
    rng = np.random.default_rng(51)
    nir = rng.uniform(-0.1, 1.2, (8, 11)).astype(np.float32)
    valid = rng.random(nir.shape) > 0.25
    result = local_nir_features(nir, valid)
    for row, col in [(0, 0), (2, 5), (5, 8), (7, 10)]:
        valid[row, col] = True
    result = local_nir_features(nir, valid)
    for row, col in [(0, 0), (2, 5), (5, 8), (7, 10)]:
        np.testing.assert_allclose(result[:, row, col], reference_window(nir, valid, row, col), rtol=1e-6, atol=1e-6)


def test_partial_handoff_is_18_bands_with_nodata_and_not_complete_22(tmp_path):
    sr = tmp_path / 'sr.tif'
    mask = tmp_path / 'valid.tif'
    profile = dict(driver='GTiff', width=9, height=8, count=6, dtype='float32',
                   crs='EPSG:32648', transform=from_origin(400000, 3420000, 30, 30), nodata=-9999)
    values = np.array([0.1, 0.15, 0.2, 0.45, 0.3, 0.25], dtype=np.float32)
    with rasterio.open(sr, 'w', **profile) as ds:
        ds.write(np.broadcast_to(values[:, None, None], (6, 8, 9)))
        ds.descriptions = ('blue', 'green', 'red', 'nir', 'swir1', 'swir2')
    valid = np.ones((8, 9), dtype=np.uint8)
    valid[0, 0] = 255
    valid[0, 1] = 0
    with rasterio.open(mask, 'w', **{**profile, 'count': 1, 'dtype': 'uint8', 'nodata': 255}) as ds:
        ds.write(valid, 1)
    meta1 = build_partial_features(sr, mask, tmp_path / 'block3', year=1992, block_rows=3,
                                   radiometry='SR_delivery')
    meta2 = build_partial_features(sr, mask, tmp_path / 'block8', year=1992, block_rows=8,
                                   radiometry='SR_delivery')
    for meta in [meta1, meta2]:
        data = json.loads(meta.read_text(encoding='utf-8'))
        assert data['status'] == 'partial_features'
        assert data['missing_features'] == ['elevation_m', 'slope_deg', 'twi', 'river_distance_m']
        assert data['feature_names'] == list(PARTIAL_FEATURE_NAMES)
        assert data['window_ground_width_m'] == 150
        assert not (meta.parent / 'features.tif').exists()
    with rasterio.open(meta1.parent / 'spectral_texture18.tif') as a, \
         rasterio.open(meta2.parent / 'spectral_texture18.tif') as b:
        assert a.count == 18
        assert a.descriptions == PARTIAL_FEATURE_NAMES
        np.testing.assert_array_equal(a.read(), b.read())
        assert np.all(a.read()[:, 0, :2] == -9999)
        expected = (0.45 - 0.2) / (0.45 + 0.2)
        assert a.read(7)[3, 3] == pytest.approx(expected)
    with rasterio.open(meta1.parent / 'valid_spectral_texture18.tif') as ds:
        assert ds.read(1)[0, :2].tolist() == [255, 0]


def test_15m_mask_uses_nearest_30m_quality_and_fusion_nodata(tmp_path):
    from rs_urban.optimized_classification.features import prepare_fusion_mask

    sr = tmp_path / 'fusion.tif'
    mask30 = tmp_path / 'quality30.tif'
    profile = dict(driver='GTiff', width=4, height=4, count=6, dtype='float32',
                   crs='EPSG:32648', transform=from_origin(400000, 3420000, 15, 15), nodata=-9999)
    values = np.full((6, 4, 4), 0.2, dtype=np.float32)
    values[0, 0, 0] = -9999
    with rasterio.open(sr, 'w', **profile) as ds:
        ds.write(values)
    with rasterio.open(mask30, 'w', **{**profile, 'width': 2, 'height': 2, 'count': 1,
                                     'dtype': 'uint8', 'nodata': 255,
                                     'transform': from_origin(400000, 3420000, 30, 30)}) as ds:
        ds.write(np.array([[1, 0], [255, 1]], dtype=np.uint8), 1)
    result = prepare_fusion_mask(sr, mask30, tmp_path / 'quality15.tif')
    with rasterio.open(result) as ds:
        np.testing.assert_array_equal(ds.read(1), [[0, 1, 0, 0], [1, 1, 0, 0],
                                                  [255, 255, 1, 1], [255, 255, 1, 1]])
    audit = json.loads(result.with_suffix('.json').read_text(encoding='utf-8'))
    assert audit['method'] == 'nearest_30m_delivery_mask_and_fusion_nodata'
    assert audit['original_pan_qa_verified'] is False
