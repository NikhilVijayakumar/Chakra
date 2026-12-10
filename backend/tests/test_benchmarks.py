"""A model's benchmark score is the average of its plot scores; benchmarking a plot again replaces its score."""
import pytest

from chakra_backend import benchmarks
from chakra_backend.errors import ChakraError


def test_board(tmp_path, monkeypatch):
    monkeypatch.setattr(benchmarks.studio, "studio_root", lambda ctx: tmp_path)
    assert benchmarks.board(None, {}) == {"categories": []}
    for model, plot, score in [("a", "p1", 40), ("a", "p2", 60), ("b", "p1", 70), ("a", "p1", 80)]:
        benchmarks.save(None, {"category": "plot", "model": model, "plot": plot, "score": score})
    (cat,) = benchmarks.board(None, {})["categories"]
    assert [(m["rank"], m["model"], m["score"], m["plots"]) for m in cat["models"]] == [(1, "a", 70.0, 2), (2, "b", 70.0, 1)]
    assert [(p["model"], p["plot"], p["score"]) for p in cat["plots"]] == [("a", "p1", 80.0), ("b", "p1", 70.0), ("a", "p2", 60.0)]
    for bad in (101, -1, "9", True, float("nan")):
        with pytest.raises(ChakraError):
            benchmarks.save(None, {"category": "plot", "model": "a", "plot": "p1", "score": bad})
