import numpy as np

from rs_urban.impervious.labels import consensus, sample_patches, split_blocks
from rs_urban.impervious.models import predictors, change_codes


def test_label_agreement_and_esa_fraction():
    clcd = np.array([[1, 2, 1, 0]])
    glc = np.array([[1, 2, 2, 2]])
    esa = np.array([[0.95, 0.10, 0.95, 0.0]])
    coverage = np.array([[1.0, 0.5, 1.0, 1.0]])
    agreed, votes = consensus([clcd, glc], esa, coverage)
    assert agreed.tolist() == [[1, 0, 0, 0]]
    assert votes.tolist() == [[3, 2, 2, 2]]


def test_patch_cap_applies_before_space_split():
    labels = np.zeros((20, 30), dtype=np.uint8)
    labels[1:19, 1:29] = 1
    valid = labels.astype(bool)
    for seed in (3, 7):
        selected = sample_patches(labels, valid, cap=4, seed=seed)
        assert len(selected) == 4
        assert len({p[2] for p in selected}) == 1
        assert all(2 <= row <= 17 and 2 <= col <= 27 for row, col, _ in selected)
    block, holdout, train = split_blocks(np.ones((100, 120), bool), 10, 2, 7)
    assert not np.any(holdout & train)
    assert not (set(block[holdout]) & set(block[train]))
    assert np.any(~train & ~holdout)


def test_neighborhood_excludes_qa_and_change_has_separate_unknown():
    sr = np.full((6, 3, 3), 0.2, np.float32)
    sr[:, 0, 0] = 80
    valid = np.ones((3, 3), bool)
    valid[0, 0] = False
    a, b, mask = predictors(sr, valid)
    assert a.shape[-1] == 10
    assert not mask[0, 0]
    np.testing.assert_allclose(b[1, 1, 10:16], 0.2)
    assert b[1, 1, 16] < 1e-5
    actual = change_codes(np.array([[2, 2, 1, 1, 3, 255]]),
                          np.array([[2, 1, 2, 1, 1, 3]]))
    np.testing.assert_array_equal(actual, [[1, 2, 3, 4, 5, 255]])


def test_review_round_trip_keeps_only_confirmed_and_preserves_design(tmp_path):
    import pandas as pd
    from affine import Affine

    from rs_urban.impervious.workflow import points, read_review, review_points, write_layer

    grid = dict(crs="EPSG:32648", transform=Affine(30, 0, 400000, 0, -30, 3420000))
    rows = [(0, 0), (0, 1), (0, 2)]
    design = points(iter(rows), grid, block_id=[7, 7, 7]).drop(columns="geometry")
    reviewed = review_points(iter(rows), grid, "1992-09-01", "2021-07-31")
    reviewed["block_id"] = 7
    reviewed["ref_1992"] = pd.array([1, 0, None], dtype="Int32")
    reviewed["evidence_1992"] = ["fixture", "", ""]
    db = tmp_path / "reference.gpkg"
    write_layer(reviewed, db, "holdout_blind")
    result = read_review(db, "holdout_blind", 1992, np.array([[2, 2, 2]]), 2, design)
    assert list(result.ref_1992) == [1]
    assert list(result.block_id) == [7]
    assert list(result.col) == [0]
    import pytest
    reviewed.geometry = reviewed.geometry.translate(xoff=30)
    write_layer(reviewed, db, "holdout_blind")
    with pytest.raises(ValueError, match="偏离冻结设计"):
        read_review(db, "holdout_blind", 1992, np.array([[2, 2, 2]]), 2, design)

def test_patch_balancing_and_fold_exclusion():
    from rs_urban.impervious.diagnostics import spatial_folds
    from rs_urban.impervious.models import patch_weights
    labels = np.array([1, 1, 1, 2, 2, 2, 2])
    patches = np.array([1, 1, 2, 3, 3, 3, 4])
    weights = patch_weights(labels, patches)
    assert np.isclose(weights[labels == 1].sum(), weights[labels == 2].sum())
    assert np.isclose(weights[:2].sum(), weights[2])
    assert np.isclose(weights[3:6].sum(), weights[6])
    blocks = np.repeat(np.arange(12), 4)
    labels = np.tile([1, 1, 2, 2], 12)
    patches = np.arange(len(labels))
    patches[0] = patches[4]
    assigned = []
    for train, test in spatial_folds(labels, blocks, patches, 42):
        assert not set(blocks[train]) & set(blocks[test])
        assert not set(patches[train]) & set(patches[test])
        assigned.extend(test)
    assert sorted(assigned) == list(range(len(labels)))


def test_rejected_reference_kept_in_map_coverage():
    from rs_urban.impervious.models import scores
    stats = scores(np.array([1, 2, 2, 1]), np.array([1, 3, 1, 0]))
    assert stats["uncertain"] == 1 and stats["missing"] == 1
    assert stats["fp"] == 1 and stats["scored"] == 2
    assert stats["coverage"] == .5


def test_agreement_map_separates_disagreement_rejection_missing_and_outside():
    from rs_urban.impervious.models import agreement_map
    a = np.array([1, 2, 1, 2, 3, 0, 255], dtype="uint8")
    b = np.array([1, 2, 2, 3, 3, 1, 255], dtype="uint8")
    np.testing.assert_array_equal(agreement_map([a,b,a]), [1,2,3,3,3,0,255])


def test_training_queue_visits_different_blocks_and_skips_completed_points():
    import pandas as pd
    from rs_urban.impervious.diagnostics import training_review_order
    points = pd.DataFrame(dict(point_id=["a", "b", "c", "d"], row=[0]*4,
                               col=range(4), block_id=[1, 1, 2, 3], x_m=range(4), y_m=[0]*4,
                               image_1992=["1992-09-01"]*4, ref_1992=[None, None, None, 2]))
    scores = [[.1, .2, .3, .4], [.9, .6, .4, .9], [.4, .4, .4, .4]]
    queue = training_review_order(points, np.ones((1,4)), scores, 1992)
    assert queue.point_id.tolist() == ["a", "c", "b"]
    assert set(queue.columns) == {"visit_order", "year", "point_id", "block_id", "x_m", "y_m", "image_date"}


def test_extra_trees_prediction_matches_feature_order_and_masks():
    from rs_urban.impervious.models import CONTEXT_FEATURES, fit_model, predict

    features = np.zeros((2, 4, len(CONTEXT_FEATURES)), dtype="float32")
    features[1, :, -1] = 1
    codes = np.array([2] * 4 + [1] * 4)
    model = fit_model("extra_trees", features.reshape(8, -1), codes, 42)
    study = np.ones((2, 4), dtype=bool)
    study[0, 0] = False
    valid = study.copy()
    valid[1, 3] = False
    hard, published, score = predict(model, features, valid, study, .65)
    np.testing.assert_array_equal(hard, [[255, 2, 2, 2], [1, 1, 1, 0]])
    np.testing.assert_array_equal(published, hard)
    assert (score[~valid] == -9999).all()
    assert score[1, 0] > score[0, 1]


def test_independent_classifiers_fit_scaler_only_on_training_fold():
    from rs_urban.impervious.models import fit_model
    from sklearn.neighbors import KNeighborsClassifier
    from sklearn.neural_network import MLPClassifier
    from sklearn.linear_model import LogisticRegression

    train = np.array([[0, i * 1000] for i in range(8)] + [[1, i * 1000] for i in range(8)], dtype=float)
    labels = np.repeat([2, 1], 8)
    for algorithm, estimator in (("mlp", MLPClassifier), ("knn", KNeighborsClassifier),
                                 ("logistic", LogisticRegression)):
        model = fit_model(algorithm, train, labels, 42)
        assert isinstance(model[-1], estimator)
        assert model[0].n_samples_seen_ == len(train)
        scores = model.predict_proba(np.array([[0, 3000], [1, 3000], [0, -5000000]], dtype=float))
        assert scores[0, 1] < .5 < scores[1, 1]
        np.testing.assert_allclose(model[0].mean_, [.5, 3500])
