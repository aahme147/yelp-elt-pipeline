"""Runs model-written SQL on Snowflake as the read-only AI user, via the guard."""
import json
import os
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv

from ai.guard import check_sql

load_dotenv(Path(__file__).parent / ".env")

ROLE = "AI_READER_ROLE"
TIMEOUT_SECONDS = 30
AUDIT_LOG = Path(__file__).parent / "audit_log.jsonl"


@dataclass
class RunResult:
    ok: bool
    question: str | None = None
    original_sql: str | None = None
    executed_sql: str | None = None
    columns: list = field(default_factory=list)
    rows: list = field(default_factory=list)
    stage: str | None = None  # "guard" or "execute" when ok is False
    error: str | None = None
    seconds: float = 0.0


def session_problem(role, secondary_roles):
    """Why this session is not read-only scoped, or None if it is."""
    if (role or "").upper() != ROLE:
        return f"current role is {role}, expected {ROLE}"
    try:
        active = json.loads(secondary_roles)["roles"]
    except (TypeError, ValueError, KeyError):
        return f"could not read secondary roles: {secondary_roles!r}"
    if active:
        return f"secondary roles are active: {active}"
    return None


def connect():
    import snowflake.connector

    conn = snowflake.connector.connect(
        account=os.environ["SNOWFLAKE_ACCOUNT"],
        user=os.environ["AI_SNOWFLAKE_USER"],
        password=os.environ["AI_SNOWFLAKE_PASSWORD"],
        warehouse=os.environ["AI_SNOWFLAKE_WAREHOUSE"],
        role=ROLE,
        database="YELP_DB",
        schema="MARTS",
        session_parameters={"STATEMENT_TIMEOUT_IN_SECONDS": TIMEOUT_SECONDS},
    )
    # secondary roles default to ALL, which would add back the permissions
    # of every other role this user has
    cur = conn.cursor()
    cur.execute("USE SECONDARY ROLES NONE")
    cur.execute("SELECT CURRENT_ROLE(), CURRENT_SECONDARY_ROLES()")
    problem = session_problem(*cur.fetchone())
    cur.close()
    if problem:
        conn.close()
        raise RuntimeError(problem)
    return conn


def log_audit(r):
    record = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "question": r.question,
        "original_sql": r.original_sql,
        "executed_sql": r.executed_sql,
        "ok": r.ok,
        "stage": r.stage,
        "error": r.error,
        "rows": len(r.rows),
        "seconds": round(r.seconds, 3),
    }
    with AUDIT_LOG.open("a") as f:
        f.write(json.dumps(record) + "\n")


def run_query(conn, sql, question=None):
    start = time.time()
    result = RunResult(ok=False, question=question, original_sql=sql)

    verdict = check_sql(sql)
    if not verdict.ok:
        result.stage, result.error = "guard", verdict.reason
    else:
        result.executed_sql = verdict.sql
        cur = conn.cursor()
        try:
            cur.execute(verdict.sql)
            result.columns = [c[0] for c in cur.description]
            result.rows = cur.fetchall()
            result.ok = True
        except Exception as e:
            result.stage, result.error = "execute", str(e).splitlines()[0]
        finally:
            cur.close()

    result.seconds = time.time() - start
    log_audit(result)
    return result


if __name__ == "__main__":
    # quick check:  python -m ai.runner
    conn = connect()
    for q, sql in [
        ("count businesses", "SELECT COUNT(*) FROM dim_business"),
        ("drop attempt", "DROP TABLE dim_business"),
        ("raw schema attempt", "SELECT * FROM raw.review_raw"),
    ]:
        r = run_query(conn, sql, question=q)
        print(f"{q:20} {'ok' if r.ok else 'blocked at ' + r.stage}  {r.error or r.rows[:3]}")
    conn.close()