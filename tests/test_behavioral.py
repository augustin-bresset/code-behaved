import math

import pytest

from code_behaved.graph.behavioral import npmi, related
from code_behaved.store import Store


def test_npmi_bounds():
    assert npmi(0.5, 0.5, 0.5) == pytest.approx(1.0)  # always together
    assert npmi(0.5, 0.4, 0.2) == pytest.approx(0.0)  # independent
    assert npmi(0.5, 0.5, 0.0) == -1.0  # never together
    assert npmi(1.0, 1.0, 1.0) == 0.0  # everywhere: no information


def test_related_ranks_partners_over_ubiquitous_helpers(store: Store):
    mine, total, ranked = related(store, "toypkg.helpers:normalize", k=20)
    assert (mine, total) == (3, 9)
    scores = {r.id: r.npmi for r in ranked}
    assert ranked[0].id == "toypkg.helpers:scale" and ranked[0].npmi == pytest.approx(1.0)
    # log runs in 8 of 9 tests: P(A,B)=3/9, P(A)=3/9, P(B)=8/9
    assert scores["toypkg.helpers:log"] == pytest.approx(math.log(9 / 8) / math.log(3))
    assert not any(r.startswith("test_") for r in scores)
    _, _, with_tests = related(store, "toypkg.helpers:normalize", k=20, include_tests=True)
    assert "test_pipeline:test_normalize" in {r.id for r in with_tests}


def test_related_without_traces(store: Store):
    assert related(store, "toypkg.shapes:Shape.area") == (0, 9, [])


def test_transitions_sum_to_one(store: Store):
    rows = store.conn.execute(
        "SELECT p_transition FROM edges WHERE source = 'toypkg.api:run_pipeline' AND dyn_count > 0"
    ).fetchall()
    assert len(rows) == 5
    assert sum(r[0] for r in rows) == pytest.approx(1.0)
