from evals.cases import CASES
from evals.cases_more import MORE


def test_hundred_questions():
    ids = [c["id"] for c in CASES + MORE]
    questions = [q for c in CASES + MORE for q in c["questions"]]
    assert len(ids) == len(set(ids))
    assert len(questions) == 102
