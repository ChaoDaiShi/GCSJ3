"""Analytical microcases for the atlas, independent of any published batch."""

import json

import numpy as np
import pytest

from serve_web import probe_pixel
from tools.web.atlas_surfaces import joint_grid, spatial_grid, write_surfaces


def test_spatial_grid_keeps_registered_pairs_and_reports_cropped_cells():
    # A 20 × 20 core, with one extra row and two extra columns on each side.
    ndvi = np.zeros((22, 24, 2), dtype=np.float32)
    ndvi[0, 0, 0] = np.nan
    core = ndvi[1:21, 2:22]
    # NW has exactly 70 pairs. Single-date values must not affect either mean.
    core[:5, :10] = [.7, .4]
    core[5:7, :10] = [.35, .75]
    core[7:9, :10] = [np.nan, .99]
    core[9, :10] = [.99, np.nan]
    # NE falls just below the threshold. SE has no valid observations.
    core[7:10, 10:, 0] = np.nan
    core[6, 10, 1] = np.nan
    core[10:, 10:] = np.nan
    core[10:, :10] = [0, .2]

    grid = spatial_grid(ndvi, {"bounds": [500000, 3400000, 500720, 3400660]}, 10)

    assert grid["start"] == [2, 1]
    assert grid["resolution"] == 300
    assert grid["x"] == [500.21, 500.51]
    # Geographic coordinates increase northward, opposite the raster row order.
    assert grid["y"] == [3400.18, 3400.48]
    assert grid["n"] == [[100, 0], [70, 69]]
    assert grid["fields"]["early"] == [[0, None], [.6, None]]
    assert grid["fields"]["late"] == [[.2, None], [.5, None]]
    assert grid["fields"]["decline"] == [[-.2, None], [.1, None]]
    assert grid["cells"] == 2
    assert (grid["population"], grid["insufficient"], grid["outside"]) == (170, 69, 127)


def test_spatial_decline_uses_unrounded_means():
    ndvi = np.full((2, 2, 2), [.5824994, .0655006])
    grid = spatial_grid(ndvi, {"bounds": [0, 0, 60, 60]}, 2)
    assert grid["fields"]["decline"] == [[.516999]]


@pytest.mark.parametrize("bounds", [[0, 0, 60, 50], [0, 0, 50, 60]])
def test_spatial_grid_requires_30_m_in_both_directions(bounds):
    with pytest.raises(ValueError, match="30米"):
        spatial_grid(np.zeros((2, 2, 2)), {"bounds": bounds}, 2)


def test_joint_grid_includes_outer_edges_and_preserves_zero_frequency():
    sample = np.array([
        [0, -.1], [.019, -.081], [.02, 0], [.8, .9],
        [-.001, .2], [.801, .2], [.5, -.101], [.5, .901],
    ])
    grid = joint_grid(sample, .02)
    assert (grid["population"], grid["outside"], grid["cells"]) == (4, 4, 3)
    assert grid["x"][:2] == [.01, .03]
    assert grid["y"][0] == -.09
    counts = np.asarray(grid["fields"]["joint"])
    assert counts.shape == (50, 40)
    assert counts[0, 0] == 2
    assert counts[5, 1] == 1
    assert counts[1, 5] == 0
    assert counts[-1, -1] == 1


def test_surface_exports_account_for_the_same_cohort_at_every_resolution(tmp_path):
    ndvi = np.full((60, 60, 2), [.3, .4])
    ndvi[:15, :15, 1] = np.nan
    ndvi[-1, -1] = [-.5, .5]  # Paired, but outside the joint histogram.
    pairs = ndvi[np.isfinite(ndvi).all(axis=2)]
    grids = write_surfaces(ndvi, pairs, {"bounds": [0, 0, 1800, 1800]}, tmp_path)
    assert set(grids) == {"spatial-450", "spatial-600", "spatial-900", "joint-10", "joint-20", "joint-25"}
    for name, grid in grids.items():
        assert json.loads((tmp_path / f"{name}.json").read_text(encoding="utf-8")) == grid
        assert grid["population"] + grid["outside"] + grid.get("insufficient", 0) == len(pairs)
        if grid["kind"] == "joint":
            assert grid["outside"] == 1


@pytest.fixture
def spectra(tmp_path):
    values = np.full((2, 3, 2, 6), np.nan, dtype=np.float32)
    values[1, 2, 0] = [.1, .2, .1, .4, .12, .09]
    values[1, 2, 1] = [.2, .1, .3, .2, .09, .12]
    values[0, 0, 1] = [.1, .2, 0, 0, .2, .1]
    path = tmp_path / "spectra.npy"
    np.save(path, values)
    return path


def test_probe_reads_both_dates_from_the_same_row_and_column(spectra):
    result = probe_pixel(spectra, column=2, row=1)
    assert (result["column"], result["row"]) == (2, 1)
    early, late = result["pair"]
    assert early["bands"] == pytest.approx([.1, .2, .1, .4, .12, .09])
    assert late["bands"] == pytest.approx([.2, .1, .3, .2, .09, .12])
    assert early["ndvi"] == pytest.approx(.6)
    assert late["ndvi"] == pytest.approx(-.2)


def test_probe_distinguishes_missing_observation_from_undefined_index(spectra):
    result = probe_pixel(spectra, column=0, row=0)
    early, late = result["pair"]
    assert early is None
    assert late["bands"][2:4] == [0, 0]
    assert late["ndvi"] is None
    json.dumps(result, allow_nan=False)


@pytest.mark.parametrize("column,row", [(-1, 0), (0, -1), (3, 0), (0, 2), (1.5, 0), (0, True)])
def test_probe_rejects_out_of_window_or_noninteger_positions(spectra, column, row):
    with pytest.raises(ValueError, match="整数像元位置"):
        probe_pixel(spectra, column, row)
