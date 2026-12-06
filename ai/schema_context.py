"""Builds the schema text the model sees: live columns plus notes about this data."""
from ai.guard import ALLOWED_TABLES

NOTES = """\
Notes about this data:
- Prefer the mart_* tables for aggregate questions. Use fact_review and the dim_*
  tables when a mart can't answer.
- Join on keys: fact_review.business_key = dim_business.business_key,
  fact_review.date_key = dim_date.date_key,
  bridge_business_category.business_key = dim_business.business_key,
  bridge_business_category.category_key = dim_category.category_key.
- bridge_business_category is many-to-many: a business appears once per category.
  Count DISTINCT business_key when you join through it.
- Two review counts exist. dim_business.review_count is what Yelp published.
  mart_business_performance.review_count is counted from the reviews loaded here.
  Use the mart one unless the question says "according to Yelp".
- Same for ratings: dim_business.stars is Yelp's published rating,
  avg_review_stars (marts) is computed from the loaded reviews.
- is_open is a boolean (is_open = TRUE). Review stars run from 1 to 5.
- Only some months of data are loaded. Don't use CURRENT_DATE(); for "recent",
  use the latest date in the data.
- Write one Snowflake SELECT, no semicolon. Use only the tables and columns above.
"""

COLUMNS_SQL = """
select table_name, column_name, data_type
from yelp_db.information_schema.columns
where table_schema = 'MARTS'
order by table_name, ordinal_position
"""


def format_columns(rows):
    tables = {}
    for table, column, data_type in rows:
        if table.lower() in ALLOWED_TABLES:
            tables.setdefault(table.lower(), []).append(f"{column.lower()} {data_type.lower()}")
    return "\n".join(f"TABLE {t} ({', '.join(cols)})" for t, cols in sorted(tables.items()))


def build_schema_context(conn, notes=True):
    cur = conn.cursor()
    cur.execute(COLUMNS_SQL)
    rows = cur.fetchall()
    cur.close()
    columns = format_columns(rows)
    if not columns:
        raise RuntimeError("no allowed tables visible in MARTS, check the role's grants")
    text = f"Schema (Snowflake, yelp_db.marts):\n{columns}"
    return f"{text}\n\n{NOTES}" if notes else text


if __name__ == "__main__":
    # print what the model sees:  python -m ai.schema_context
    from ai.runner import connect

    conn = connect()
    print(build_schema_context(conn))
    conn.close()