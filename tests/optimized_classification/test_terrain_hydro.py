"""Analytic terrain/distance checks and complete handoff validation."""

import json
from pathlib import Path

import geopandas as gpd
import numpy as np
import rasterio
from rasterio.transform import from_origin
from shapely.geometry import LineString

from rs_urban.contracts import ProjectContext
from rs_urban.optimized_classification.contracts import FEATURE_NAMES, GridKey
from rs_urban.optimized_classification.inputs import load_inputs
from rs_urban.optimized_classification.terrain_hydro import (
    append_static_features,
    compute_static_covariates,
    river_distance_grid,
)


def test_exact_pixel_center_to_line_distance():
    transform = from_origin(0, 90, 30, 30)
    # Pixel center x is 15,45,75; line lies at x=15.
    rivers = gpd.GeoDataFrame(geometry=[LineString([(15, -100), (15, 200)])], crs='EPSG:32648')
    distance = river_distance_grid(rivers, transform, height=3, width=3)
    np.testing.assert_allclose(distance, [[0, 30, 60]] * 3)


def test_plane_terrain_slope_and_twi_are_real_finite_values(tmp_path):
    dem = tmp_path / 'dem.tif'
    transform = from_origin(400000, 3420000, 30, 30)
    rows, cols = np.indices((17, 17))
    values = (500 + cols * 30).astype('float32')  # dz/dx=1 -> 45 degrees.
    profile = dict(driver='GTiff', width=17, height=17, count=1, dtype='float32',
                   crs='EPSG:32648', transform=transform, nodata=-9999)
    with rasterio.open(dem, 'w', **profile) as ds:
        ds.write(values, 1)
    target = transform * rasterio.Affine.translation(4, 4)
    rivers = gpd.GeoDataFrame(geometry=[LineString([(400135, 3419000), (400135, 3421000)])], crs='EPSG:32648')
    output = compute_static_covariates(dem, rivers, target, 'EPSG:32648', 9, 9,
                                       smooth_window=1, buffer_cells=3)
    assert output.shape == (4, 9, 9)
    np.testing.assert_allclose(output[0], values[4:13, 4:13], atol=1e-4)
    np.testing.assert_allclose(output[1], 45, atol=1e-4)
    assert np.isfinite(output).all() and np.all(output != -9999)
    # The padded plane is 15 cells wide, with all flow directly west.
    # Target columns 3..11 therefore receive 12..4 cells; tan(45 deg)=1.
    expected_twi = np.broadcast_to(np.log(np.arange(12,3,-1)*30), (9,9))
    np.testing.assert_allclose(output[2],expected_twi,rtol=1e-6)
    np.testing.assert_allclose(output[3, :, 0], 0, atol=1e-5)
    np.testing.assert_allclose(output[3, :, 1], 30, atol=1e-5)


def test_complete_stack_preserves_18_bands_and_masks_missing_terrain(tmp_path):
    root = tmp_path / 'case'
    directory = root / 'data/processed/optimized_classification/2021/30m'
    directory.mkdir(parents=True)
    transform = from_origin(400000, 3420000, 30, 30)
    profile = dict(driver='GTiff', width=4, height=4, count=18, dtype='float32',
                   crs='EPSG:32648', transform=transform, nodata=-9999)
    partial = np.full((18, 4, 4), 0.25, dtype='float32')
    partial[:, 0, 0] = -9999
    with rasterio.open(directory/'spectral_texture18.tif', 'w', **profile) as ds:
        ds.write(partial); ds.descriptions = FEATURE_NAMES[:18]
    mask = np.ones((4, 4), dtype='uint8'); mask[0, 0] = 255
    with rasterio.open(directory/'valid_spectral_texture18.tif', 'w', **{**profile, 'count':1, 'dtype':'uint8', 'nodata':255}) as ds:
        ds.write(mask, 1)
    (directory/'spectral_texture18.json').write_text(json.dumps({'radiometry':'SR_delivery'}),encoding='utf-8')
    static = np.full((4, 4, 4), 10, dtype='float32'); static[:, 1, 1] = -9999
    static_path = root/'static.tif'
    with rasterio.open(static_path, 'w', **{**profile, 'count':4}) as ds:ds.write(static)
    grid = {'schema_version':1,'crs':'EPSG:32648','bounds':[400000,3419880,400120,3420000],
            'resolution':[30,30],'width':4,'height':4,'transform':list(transform.to_gdal())}
    grids = directory.parent.parent/'grids';grids.mkdir()
    (grids/'grid_30m.json').write_text(json.dumps(grid),encoding='utf-8')
    metadata = append_static_features(directory, static_path, {'source_epoch':'static_reference'})
    ctx = ProjectContext(root=root, data=root/'data', outputs=root/'outputs', reports=root/'reports', scratch=root/'.cache', config={})
    loaded = load_inputs(ctx, GridKey(2021,30))
    with rasterio.open(loaded.features) as ds, rasterio.open(loaded.valid_mask) as vm:
        assert ds.count==22 and ds.descriptions==FEATURE_NAMES
        np.testing.assert_array_equal(ds.read()[:18,2:,2:],partial[:,2:,2:])
        assert np.all(ds.read()[:,1,1]==-9999)
        assert vm.read(1)[0,0]==255 and vm.read(1)[1,1]==0
    audit=json.loads(metadata.read_text(encoding='utf-8'))
    assert audit['technical_handoff_complete'] is True
    assert audit['period_specific_source_verified'] is False
