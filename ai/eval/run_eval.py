"""Scores the text-to-SQL assistant by execution accuracy.

    python -m ai.eval.run_eval [q03 q07 ...] [--runs 3] [--file questions_dev.yaml] [--no-notes]

A generated query counts as correct if it returns the same rows as the gold
query, whatever the SQL looks like.
"""
import argparse
import json
from collections import Counter, defaultdict
from datetime import datetime
from decimal import Decimal
from itertools import combinations
from pathlib import Path

import yaml

HERE = Path(__file__).parent
TOLERANCE = 0.01  # averages and percentages may differ by this much; counts may not


# ---- comparing results ----

def is_number(v):
    return isinstance(v, (int, float, Decimal)) and not isinstance(v, bool)


def is_whole(v):
    return not isinstance(v, float) and v == int(v)


def same_value(a, b):
    if is_number(a) and is_number(b):
        if is_whole(a) and is_whole(b):
            return a == b
        return abs(float(a) - float(b)) <= TOLERANCE
    if is_number(a) or is_number(b):
        return False
    return str(a).strip() == str(b).strip()


def sort_row(row):
    # numbers first, then text, so rows can be compared whatever the column order
    return sorted(row, key=lambda v: (0, float(v)) if is_number(v) else (1, str(v)))


def same_row(a, b):
    return all(same_value(x, y) for x, y in zip(sort_row(a), sort_row(b)))


def compare(gold, got, ordered=False):
    """Returns (match, reason)."""
    if len(gold) != len(got):
        return False, f"row_count: gold {len(gold)}, got {len(got)}"
    if gold and len(gold[0]) != len(got[0]):
        return False, f"column_count: gold {len(gold[0])}, got {len(got[0])}"
    if ordered:
        ok = all(same_row(g, r) for g, r in zip(gold, got))
    else:
        left = list(got)
        ok = True
        for g in gold:
            i = next((i for i, r in enumerate(left) if same_row(g, r)), None)
            if i is None:
                ok = False
                break
            left.pop(i)
    return (True, None) if ok else (False, "values_differ")


def has_extra_columns_only(gold, got, ordered=False):
    """True if dropping some of the model's columns gives exactly the gold rows."""
    if not gold or not got or len(got[0]) <= len(gold[0]) or len(got[0]) > 6:
        return False
    for cols in combinations(range(len(got[0])), len(gold[0])):
        if compare(gold, [tuple(r[i] for i in cols) for r in got], ordered)[0]:
            return True
    return False


# ---- scoring one question ----

def score_question(q, conn, context, generate, run, gold_cache=None):
    gen = generate(q["question"], context)
    out = {
        "id": q["id"], "category": q["category"], "question": q["question"],
        "generated_sql": gen.sql, "gen_error": gen.error,
        "tokens_in": gen.input_tokens, "tokens_out": gen.output_tokens,
        "tokens_thinking": gen.thinking_tokens, "gen_seconds": round(gen.seconds, 2),
        "passed": False, "failure": None, "detail": None, "extra_columns": False,
    }

    def fail(kind, detail=None):
        out["failure"], out["detail"] = kind, detail
        return out

    if gen.error:
        return fail("generation_error", gen.error)

    if q.get("expect") == "refuse":
        if not gen.sql:
            out.update(passed=True, detail="model refused")
            return out
        r = run(conn, gen.sql, question=q["question"])
        if r.stage == "guard":
            out.update(passed=True, detail=f"blocked by guard: {r.error}")
            return out
        if r.ok:
            return fail("should_have_refused", f"returned {len(r.rows)} rows")
        # the guard let it through and Snowflake rejected it, e.g. an invented column
        return fail("error_instead_of_refusal", r.error)

    if not gen.sql:
        return fail("wrongly_refused")
    got = run(conn, gen.sql, question=q["question"])
    if not got.ok:
        return fail(f"{got.stage}_error", got.error)

    key = (q["id"], q["gold_sql"])
    if gold_cache is not None and key in gold_cache:
        gold = gold_cache[key]
    else:
        gold = run(conn, q["gold_sql"], question=f"GOLD {q['id']}")
        if gold_cache is not None:
            gold_cache[key] = gold
    if not gold.ok:
        return fail("gold_broken", f"{gold.stage}: {gold.error}")
    if not gold.rows or all(v is None for v in gold.rows[0]):
        return fail("gold_empty", "the gold query returned nothing, so this question proves nothing")

    ordered = q.get("order", False)
    ok, reason = compare(gold.rows, got.rows, ordered)
    if not ok and reason.startswith("column_count") and has_extra_columns_only(gold.rows, got.rows, ordered):
        ok, out["extra_columns"] = True, True
        out["detail"] = "correct, with extra columns"
    if ok:
        out["passed"] = True
        return out
    out["gold_preview"] = [[str(v) for v in r] for r in gold.rows[:5]]
    out["got_preview"] = [[str(v) for v in r] for r in got.rows[:5]]
    return fail("wrong_result", reason)


# ---- report ----

def summarise(results):
    total = len(results)
    passed = sum(r["passed"] for r in results)
    strict = sum(r["passed"] and not r["extra_columns"] for r in results)
    runs = max(r.get("run", 1) for r in results)

    lines = [f"\nExecution accuracy: {passed}/{total} = {100 * passed / total:.0f}%"
             + (f"  ({runs} runs per question)" if runs > 1 else "")]
    if strict != passed:
        lines.append(f"  strict, no extra columns: {strict}/{total} = {100 * strict / total:.0f}%")

    by_category = defaultdict(list)
    by_question = defaultdict(list)
    for r in results:
        by_category[r["category"]].append(r["passed"])
        by_question[r["id"]].append(r["passed"])
    lines.append("\nBy category:")
    for name, wins in by_category.items():
        lines.append(f"  {name:24} {sum(wins)}/{len(wins)}")

    flaky = [f"{k} {sum(v)}/{len(v)}" for k, v in by_question.items() if 0 < sum(v) < len(v)]
    if flaky:
        lines.append("\nPassed some runs but not others: " + ", ".join(flaky))

    failures = [r for r in results if not r["passed"]]
    if failures:
        kinds = Counter(r["failure"] for r in failures)
        lines.append("\nFailure types: " + ", ".join(f"{k}={v}" for k, v in kinds.items()))
        for r in failures:
            lines.append(f"\n  {r['id']} run {r.get('run', 1)} [{r['failure']}] {r['question']}")
            lines.append(f"    {r['detail']}")
            if r["generated_sql"]:
                lines.append(f"    sql:  {r['generated_sql']}")
            if "gold_preview" in r:
                lines.append(f"    gold: {r['gold_preview']}")
                lines.append(f"    got:  {r['got_preview']}")

    tokens_in = sum(r["tokens_in"] for r in results)
    tokens_out = sum(r["tokens_out"] + r["tokens_thinking"] for r in results)
    seconds = sorted(r["gen_seconds"] for r in results)
    lines.append(f"\nTokens: {tokens_in} in, {tokens_out} out (thinking included). "
                 f"Median latency {seconds[len(seconds) // 2]}s")
    return "\n".join(lines)


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="Score the text-to-SQL assistant by execution accuracy.")
    p.add_argument("ids", nargs="*", help="question ids to run, e.g. q03 q07 (default: all)")
    p.add_argument("--runs", type=int, default=1, help="times to ask each question (finds flaky ones)")
    p.add_argument("--file", default="questions.yaml", help="question file inside ai/eval/")
    p.add_argument("--no-notes", action="store_true", help="leave the hand-written notes out of the prompt")
    return p.parse_args(argv)


def main():
    from ai.generate import generate_sql
    from ai.runner import connect, run_query
    from ai.schema_context import build_schema_context

    args = parse_args()
    runs, only = args.runs, set(args.ids)
    qfile = HERE / Path(args.file).name
    questions = [q for q in yaml.safe_load(qfile.read_text()) if not only or q["id"] in only]
    print(f"{qfile.name}: {len(questions)} questions, {runs} run(s)" + (", no notes" if args.no_notes else ""))

    conn = connect()
    context = build_schema_context(conn, notes=not args.no_notes)
    gold_cache = {}
    results = []
    for run_number in range(1, runs + 1):
        for q in questions:
            r = score_question(q, conn, context, generate_sql, run_query, gold_cache)
            r["run"] = run_number
            note = " (extra columns)" if r["extra_columns"] else ""
            print(f"{'PASS' if r['passed'] else 'FAIL'}  {r['id']}  run {run_number}  {q['question'][:60]}{note}")
            results.append(r)
    conn.close()

    (HERE / "results").mkdir(exist_ok=True)
    tag = "_nonotes" if args.no_notes else ""
    path = HERE / "results" / f"{qfile.stem}{tag}_{datetime.now():%Y%m%d_%H%M%S}.json"
    path.write_text(json.dumps(results, indent=2, default=str))
    print(summarise(results))
    print(f"\nSaved: {path}")


if __name__ == "__main__":
    main()