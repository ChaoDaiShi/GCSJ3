import numpy as np
from skimage.measure import label

from rs_urban.optimized_classification.objects import segment_scene


def test_tiled_scene_covers_valid_pixels_with_connected_unique_objects():
    rng = np.random.default_rng(42)
    image = rng.random((34, 35, 3), dtype=np.float32)
    valid = np.ones((34, 35), dtype=bool)
    valid[8:24, 16:18] = False
    valid[-1, :] = False
    segments = segment_scene(image, valid, 6, 15, tile_size=16, halo=4)
    assert np.array_equal(segments > 0, valid)
    assert label(segments, background=0, connectivity=1).max() == len(np.unique(segments[valid]))
