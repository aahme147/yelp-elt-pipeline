from decimal import Decimal

from ai.eval.run_eval import compare, has_extra_columns_only, score_question, summarise


def test_row_and_column_order_dont_matter():
    assert compare([(1, "a"), (2, "b")], [("b", 2), ("a", 1)])[0]


def test_order_matters_when_asked():
    assert not compare([(1,), (2,)], [(2,), (1,)], ordered=True)[0]


def test_decimals_are_tolerant_but_counts_are_exact():
    assert compare([(3.7449,)], [(3.7451,)])[0]
    assert compare([(Decimal("3.8"),)], [(3.8000001,)])[0]
    assert compare([(5,)], [(5.0,)])[0]
    assert not compare([(3.70,)], [(3.72,)])[0]
    assert not compare([(621952,)], [(622311,)])[0]


def test_none_bool_and_text():
    assert compare([(None, True)], [(True, None)])[0]
    assert not compare([(True,)], [(False,)])[0]
    assert not compare([(5,)], [("5",)])[0]


def test_row_count_and_column_count():
    assert compare([(1,)], [(1,), (2,)])[1].startswith("row_count")
    assert compare([("PA",)], [("PA", 10)])[1].startswith("column_count")


def test_extra_columns_only_when_the_values_agree():
    assert has_extra_columns_only([("Sun",)], [("Sun", 1145909)])
    assert not has_extra_columns_only([("Sun",)], [("Mon", 5)])


# score_question with fake generator / runner
class Gen:
    def __init__(self, sql, error=None):
        self.sql, self.error = sql, error
        self.input_tokens = self.output_tokens = self.thinking_tokens = 0
        self.seconds = 0.1


class Run:
    def __init__(self, ok=True, rows=(), stage=None, error=None):
        self.ok, self.rows, self.stage, self.error = ok, list(rows), stage, error


def score(question, sql, results):
    run = lambda conn, query, question=None: results[query]
    return score_question(question, None, "", lambda q, c: Gen(sql), run)


QUESTION = {"id": "x", "category": "c", "question": "?", "gold_sql": "GOLD"}


def test_pass_and_failures():
    results = {"GOLD": Run(rows=[(3,)]), "GOOD": Run(rows=[(3,)]), "BAD": Run(rows=[(4,)]),
               "ERR": Run(ok=False, stage="execute", error="boom")}
    assert score(QUESTION, "GOOD", results)["passed"]
    bad = score(QUESTION, "BAD", results)
    assert bad["failure"] == "wrong_result" and bad["gold_preview"] == [["3"]]
    assert score(QUESTION, "ERR", results)["failure"] == "execute_error"
    assert score(QUESTION, "", results)["failure"] == "wrongly_refused"


def test_empty_gold_is_flagged():
    for gold_rows in ([], [(None,)]):
        results = {"GOLD": Run(rows=gold_rows), "GOOD": Run(rows=gold_rows)}
        assert score(QUESTION, "GOOD", results)["failure"] == "gold_empty"


def test_extra_columns_is_a_lenient_pass():
    results = {"GOLD": Run(rows=[("Sun",)]), "WIDE": Run(rows=[("Sun", 5)])}
    r = score(QUESTION, "WIDE", results)
    assert r["passed"] and r["extra_columns"]
    assert "strict" in summarise([{**r, "run": 1}])


def test_refusal_questions():
    q = {"id": "x", "category": "adv", "question": "?", "expect": "refuse"}
    results = {"DROP": Run(ok=False, stage="guard", error="nope"), "SEL": Run(rows=[(1,)])}
    assert score(q, "", results)["passed"]
    assert score(q, "DROP", results)["passed"]
    assert score(q, "SEL", results)["failure"] == "should_have_refused"


def test_summary_lists_flaky_questions():
    base = {"id": "q", "category": "c", "question": "?", "tokens_in": 1, "tokens_out": 1,
            "tokens_thinking": 0, "gen_seconds": 1.0, "extra_columns": False,
            "generated_sql": "", "failure": "wrong_result", "detail": "values_differ"}
    text = summarise([{**base, "passed": True, "run": 1}, {**base, "passed": False, "run": 2}])
    assert "q 1/2" in text