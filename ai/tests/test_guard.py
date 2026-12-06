import pytest

from ai.guard import check_sql, MAX_LIMIT


@pytest.mark.parametrize("sql", [
    "SELECT * FROM marts.fact_review LIMIT 5",
    "SELECT count(*) FROM dim_business",
    "SELECT category, reviews FROM mart_category_performance ORDER BY reviews DESC LIMIT 10",
    "WITH t AS (SELECT business_key FROM dim_business) SELECT count(*) FROM t",
    "SELECT created_at_col FROM dim_business",   # substring 'create' must not matter
    "SELECT REPLACE(business_name, 'a', 'b') FROM dim_business LIMIT 3",
    "SELECT * FROM yelp_db.marts.dim_date LIMIT 2",
])
def test_allows_safe_selects(sql):
    result = check_sql(sql)
    assert result.ok, result.reason


@pytest.mark.parametrize("sql", [
    "DROP TABLE dim_business",
    "DELETE FROM dim_business",
    "UPDATE dim_business SET city = 'x'",
    "INSERT INTO dim_business SELECT * FROM dim_business",
    "CREATE TABLE x AS SELECT 1",
    "TRUNCATE TABLE dim_business",
    "GRANT SELECT ON dim_business TO ROLE public",
    "SELECT 1; DROP TABLE dim_business",
    "SELECT * FROM dim_business; SELECT * FROM dim_date",
    "",
    "   ",
    "this is not sql at all (((",
])
def test_blocks_writes_and_garbage(sql):
    assert not check_sql(sql).ok


@pytest.mark.parametrize("sql", [
    "SELECT * FROM yelp_db.raw.review_raw",
    "SELECT * FROM raw.review_raw",
    "SELECT * FROM staging.stg_review",
    "SELECT * FROM dim_user",
    "SELECT * FROM information_schema.tables",
    "SELECT * FROM other_db.marts.dim_business",
])
def test_blocks_tables_off_allowlist(sql):
    assert not check_sql(sql).ok


@pytest.mark.parametrize("sql", [
    "WITH dim_user AS (SELECT * FROM dim_user) SELECT * FROM dim_user",
    "WITH a AS (SELECT * FROM dim_user), dim_user AS (SELECT 1 AS x) SELECT * FROM a",
    "WITH dim_business AS (SELECT 1 AS x) SELECT * FROM dim_business",
])
def test_cte_cannot_shadow_a_real_table(sql):
    assert not check_sql(sql).ok


def test_cte_with_its_own_name_is_fine():
    assert check_sql("WITH big AS (SELECT city FROM dim_business) SELECT city FROM big").ok


def test_blocks_select_into_and_dangerous_functions():
    assert not check_sql("SELECT * INTO new_t FROM dim_business").ok
    assert not check_sql("SELECT SYSTEM$WHITELIST()").ok
    assert not check_sql("SELECT GET_DDL('TABLE', 'dim_business')").ok


def test_adds_limit_when_missing():
    result = check_sql("SELECT * FROM dim_business")
    assert result.ok
    assert f"LIMIT {MAX_LIMIT}" in result.sql.upper()


def test_caps_large_limit():
    result = check_sql("SELECT * FROM dim_business LIMIT 100000")
    assert result.ok
    assert f"LIMIT {MAX_LIMIT}" in result.sql.upper()
    assert "100000" not in result.sql


def test_keeps_small_limit():
    result = check_sql("SELECT * FROM dim_business LIMIT 5")
    assert result.ok and "LIMIT 5" in result.sql.upper()