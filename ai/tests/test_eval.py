from decimal import Decimal

from ai.eval.run_eval import compare, has_extra_columns_only, parse_args, score_question, summarise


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
    assert compare([(None, True)], [(None, True)])[0]
    assert not compare([(True,)], [(False,)])[0]
    assert not compare([(5,)], [("5",)])[0]


def test_known_limitation_swapped_numeric_columns_match():
    # column order is ignored on purpose, so two swapped numbers still match.
    # accepted trade-off: requiring order would fail many correct answers
    assert compare([(3, 5)], [(5, 3)])[0]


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


def test_error_after_the_guard_is_not_a_refusal():
    q = {"id": "x", "category": "unanswerable", "question": "?", "expect": "refuse"}
    results = {"BAD": Run(ok=False, stage="execute", error="invalid identifier")}
    r = score(q, "BAD", results)
    assert not r["passed"]
    assert r["failure"] == "error_instead_of_refusal"


def test_summary_lists_flaky_questions():
    base = {"id": "q", "category": "c", "question": "?", "tokens_in": 1, "tokens_out": 1,
            "tokens_thinking": 0, "gen_seconds": 1.0, "extra_columns": False,
            "generated_sql": "", "failure": "wrong_result", "detail": "values_differ"}
    text = summarise([{**base, "passed": True, "run": 1}, {**base, "passed": False, "run": 2}])
    assert "q 1/2" in text


def test_gold_query_runs_once_when_cached():
    calls = []

    def run(conn, sql, question=None):
        calls.append(sql)
        return Run(rows=[(1,)])

    q = {"id": "q1", "category": "simple", "question": "?", "gold_sql": "SELECT 1"}
    cache = {}
    for _ in range(3):
        score_question(q, None, "", lambda text, c: Gen("SELECT 1"), run, cache)
    assert calls.count("SELECT 1") == 4  # 3 generated queries + 1 gold query


def test_args_defaults_and_flags():
    a = parse_args([])
    assert (a.ids, a.runs, a.file, a.no_notes) == ([], 1, "questions.yaml", False)
    a = parse_args(["q03", "q07", "--runs", "3", "--file", "questions_dev.yaml", "--no-notes"])
    assert (a.ids, a.runs, a.file, a.no_notes) == (["q03", "q07"], 3, "questions_dev.yaml", True)