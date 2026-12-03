"""Checks that SQL written by the model is one read-only SELECT on allowed tables.

The query we run is the one sqlglot prints back from the parsed tree, not the
original text. The read-only Snowflake role is the second layer behind this.
"""
from dataclasses import dataclass

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError

MAX_LIMIT = 100

ALLOWED_TABLES = {
    "mart_business_performance",
    "mart_category_performance",
    "mart_monthly_review_trends",
    "mart_user_activity",
    "dim_business",
    "dim_category",
    "dim_date",
    "bridge_business_category",
    "fact_review",
}

# every table in the marts schema. A CTE may not reuse one of these names,
# otherwise `WITH dim_user AS (SELECT * FROM dim_user)` slips past the allowlist.
ALL_MARTS_TABLES = ALLOWED_TABLES | {"dim_user", "fact_tip", "fact_checkin"}

BANNED_FUNCTIONS = {"get_ddl", "result_scan", "last_query_id", "get_presigned_url"}


@dataclass
class GuardResult:
    ok: bool
    sql: str | None = None
    reason: str | None = None


def _no(reason):
    return GuardResult(ok=False, reason=reason)


def check_sql(sql):
    if not sql or not sql.strip():
        return _no("empty query")

    try:
        statements = [s for s in sqlglot.parse(sql, read="snowflake") if s]
    except SqlglotError as e:
        return _no(f"could not parse: {e}")
    if len(statements) != 1:
        return _no("exactly one statement is allowed")

    tree = statements[0]
    # drop, delete, insert, grant, use... all parse to something other than Select
    if not isinstance(tree, exp.Select):
        return _no(f"only SELECT is allowed, got {type(tree).__name__}")
    if tree.find(exp.Into):
        return _no("SELECT INTO is not allowed")

    for fn in tree.find_all(exp.Anonymous):
        name = fn.name.lower()
        if name.startswith("system$") or name in BANNED_FUNCTIONS:
            return _no(f"function not allowed: {fn.name}")

    cte_names = set()
    for cte in tree.find_all(exp.CTE):
        name = cte.alias_or_name.lower()
        if name in ALL_MARTS_TABLES:
            return _no(f"CTE name shadows a real table: {name}")
        cte_names.add(name)

    for table in tree.find_all(exp.Table):
        name = table.name.lower()
        if name in cte_names and not table.db:
            continue
        if name not in ALLOWED_TABLES:
            return _no(f"table not allowed: {table.name or table.sql()}")
        if table.db and table.db.lower() != "marts":
            return _no(f"schema not allowed: {table.db}")
        if table.catalog and table.catalog.lower() != "yelp_db":
            return _no(f"database not allowed: {table.catalog}")

    limit = tree.args.get("limit")
    if limit is None:
        tree = tree.limit(MAX_LIMIT)
    else:
        try:
            too_big = int(limit.expression.name) > MAX_LIMIT
        except ValueError:
            return _no("LIMIT must be a number")
        if too_big:
            tree = tree.limit(MAX_LIMIT)

    return GuardResult(ok=True, sql=tree.sql(dialect="snowflake"))