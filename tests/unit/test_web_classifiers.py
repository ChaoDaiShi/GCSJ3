import numpy as np
import pandas as pd


def test_fractional_grid_totals_match_clipped_30m_cells():
    from rasterio.transform import from_origin
    from shapely.geometry import Polygon, box
    from tools.web.web_analysis import grid_weights

    # 该斜边同时穿过 30 米像元和 500 米分析网格，检验分数面积及行列方向。
    district = Polygon([(405, 455), (575, 417), (555, 587), (420, 570)])
    grid, weights = grid_weights(district, from_origin(400, 600, 30, 30), (7, 6), 'EPSG:32648')
    mask = np.zeros((7, 6), dtype=bool)
    mask[1:6, 1:4] = True
    rect = box(430, 420, 520, 570)
    np.testing.assert_allclose(weights @ mask.ravel(), grid.geometry.intersection(rect).area, atol=1e-7)
    assert len(grid) == 4 and np.isclose(grid.area_m2.sum(), district.area)


def test_built_ellipse_uses_area_after_boundary_clip():
    from rasterio.transform import from_origin
    from shapely.geometry import box
    from tools.web.web_analysis import built_ellipse

    result = built_ellipse(np.array([[True, False, True]]), from_origin(0, 30, 30, 30),
                           'EPSG:32648', box(0, 0, 75, 30))
    assert np.isclose(result['x'], (30 * 15 + 15 * 67.5) / 45)
    assert np.isclose(result['y'], 15)


def test_group_accuracy_keeps_each_group_equally_weighted():
    from tools.web.classifier_comparison import group_accuracy

    # 一个地块组只有一个点，另一个有三个点。等权精度 1/2，按格子计则为 3/4。
    correct = np.array([False, True, True, True])
    accuracy, groups = group_accuracy(correct, pd.Series(["a", "b", "b", "b"]))
    assert accuracy == 0.5
    assert groups == [{"correct": 0, "total": 1}, {"correct": 3, "total": 3}]


def test_same_run_accuracy_and_manifest_bypass_cache(tmp_path):
    from http.server import ThreadingHTTPServer
    from threading import Thread
    from urllib.request import urlopen
    from serve_web import handler

    api = tmp_path / "api"
    folder = api / "runs" / "same-batch"
    folder.mkdir(parents=True)
    (api / "manifest.json").write_text("{}", encoding="utf-8")
    (tmp_path / "index.html").write_text("dashboard", encoding="utf-8")
    with ThreadingHTTPServer(("127.0.0.1", 0), handler(api, tmp_path, tmp_path)) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            base = f"http://127.0.0.1:{server.server_port}"
            with urlopen(base + "/workbench", timeout=5) as response:
                assert response.headers["Cache-Control"] == "no-cache"
            with urlopen(base + "/api/v1/manifest.json", timeout=5) as response:
                assert response.headers["Cache-Control"] == "no-store"
            for rows in (4, 11):
                (folder / "accuracy.json").write_text(str(rows), encoding="utf-8")
                with urlopen(base + "/api/v1/runs/same-batch/accuracy.json", timeout=5) as response:
                    assert response.headers["Cache-Control"] == "no-store"
                    assert int(response.read()) == rows
        finally:
            server.shutdown()
            thread.join()


def test_four_class_extra_trees_preserves_22_features_and_land_codes():
    from sklearn.ensemble import ExtraTreesClassifier
    from rs_urban.classify import fit_single_model
    from rs_urban.optimized_classification.contracts import FEATURE_NAMES
    from tools.web.classifier_comparison import OBJECT_IDS, object_map

    # 四种地类各有四个独立对象，特征列按生产契约排列，类别从 1 开始。
    labels = np.repeat([1, 2, 3, 4], 4)
    features = pd.DataFrame(np.tile(labels[:, None], (1, 22)), columns=FEATURE_NAMES)
    model = fit_single_model("extra_trees", features, labels, 42)
    assert "object_extra_trees" in OBJECT_IDS
    assert isinstance(model, ExtraTreesClassifier)
    assert (model.n_estimators, model.min_samples_leaf, model.bootstrap) == (240, 2, False)
    assert list(model.feature_names_in_) == list(FEATURE_NAMES)
    encoded = model.predict_proba(features.iloc[::4]).argmax(axis=1)
    result = object_map([9, 2, 5, 3], encoded, np.array([[0, 2, 9, 5, 3]]), model.classes_)
    np.testing.assert_array_equal(result, [[0, 2, 1, 3, 4]])


def test_transition_csv_uses_joint_valid_area_and_excludes_retained(tmp_path):
    from tools.web.classifier_comparison import transition_rows, write_transitions

    # 1992 行、2021 列。第三格只占半个边界像元，最后两格分别缺测一期。
    units = [("510114", "新都区", np.arange(5), np.array([900, 900, 450, 900, 900]))]
    rows = transition_rows(np.array([1, 2, 1, 0, 4]), np.array([1, 1, 3, 1, 0]), units)
    assert np.isclose(rows[0]["coverage_pct"], 100 * 2250 / 4050)
    path = tmp_path / "transition.csv"
    write_transitions(path, "object_extra_trees", rows)
    table = pd.read_csv(path)
    assert len(table) == 4
    assert table.loc[0, "1992年地类"] == "建设用地"
    np.testing.assert_allclose(table.loc[0, ["保留_km2", "转入_km2", "转出_km2", "净转入_km2"]].astype(float),
                               [0.0009, 0.0009, 0.00045, 0.00045])
    assert np.isclose(table["净转入_km2"].sum(), 0)


def test_pairs_include_consensus_and_align_by_point_not_row(tmp_path):
    from tools.web.publish_impervious import paired_results

    rows = []
    members = ["first", "second", "third"]
    for model, values in zip(members, [[1, 2, 1], [1, 3, 1], [1, 2, 1]]):
        for i, value in enumerate(values):
            rows.append(dict(year=1992, method=model, point_id=i, label=[1, 2, 2][i],
                             fold=i, published=value, hard=2 if value == 3 else value))
    pd.DataFrame(rows).sample(frac=1, random_state=4).to_csv(tmp_path/"weak_oof_predictions.csv", index=False)
    result = paired_results(tmp_path, members)
    assert len(result) == 9  # 三单模型共三组；出图时额外有三组和一致图的配对。
    pair = next(p for p in result if set(p["models"]) == {"first", "E_agreement"})
    assert pair["decision"] == "published" and pair["n"] == 2
    assert pair["models"]["first"]["fp"] == pair["models"]["E_agreement"]["fp"] == 1
    assert pair["models"]["first"]["fn"] == 0


def test_object_predictions_use_stacking_label_order():
    from tools.web.classifier_comparison import object_map

    ids = np.array([5, 2])
    segments = np.array([[0, 2], [5, 5]], dtype=np.uint32)
    # Stacking 内部 0..3 编码，输出地类 1..4，区外像元继续保留为 0。
    encoded = np.array([3, 0])
    np.testing.assert_array_equal(object_map(ids, encoded, segments, np.arange(1, 5)),
                                  [[0, 1], [4, 4]])


def test_disagreement_is_not_necessarily_a_correction():
    from tools.web.classifier_comparison import paired_changes

    truth = np.array([1, 2, 3, 4, 1])
    a = np.array([1, 1, 1, 4, 3])
    b = np.array([2, 2, 2, 4, 1])
    assert paired_changes(truth, {"a": a, "b": b}) == [
        {"disagree": 4, "only_correct": {"a": 1, "b": 2}}
    ]
