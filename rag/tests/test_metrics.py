import pytest

from eval.metrics import by_segment, mrr, ndcg_at_k, per_query, percentile, precision_at_k, recall_at_k


def test_basic_metrics():
    ranked = ["a", "b", "c", "d"]
    assert recall_at_k(ranked, {"c", "z"}, 3) == 0.5
    assert precision_at_k(ranked, {"a", "c"}, 4) == 0.5
    assert mrr(ranked, {"c"}) == pytest.approx(1 / 3)
    assert mrr(ranked, {"z"}) == 0.0


def test_ndcg_graded():
    assert ndcg_at_k(["a", "b"], {"a": 2, "b": 1}, 10) == pytest.approx(1.0)
    assert ndcg_at_k(["b", "a"], {"a": 2, "b": 1}, 10) < 1.0
    assert ndcg_at_k(["x"], {"a": 2}, 10) == 0.0


def test_known_item_per_query():
    m = per_query(["x", "gold", "y"], {"gold": 2})
    assert m["R@5"] == 1.0 and m["MRR"] == 0.5 and m["Hit@5"] == 1.0


def test_by_segment_and_percentile():
    rows = [{"segment": {"family": "data"}, "metrics": {"R@5": 1.0}},
            {"segment": {"family": "software"}, "metrics": {"R@5": 0.0}}]
    seg = by_segment(rows, ("family",))
    assert seg["All"] == {"n": 2, "R@5": 0.5} and seg["family=data"]["R@5"] == 1.0
    assert percentile([1, 2, 3, 4], 50) == 2.5
