{{ config(tags=['reconcile']) }}
with counts as (
    select
        (select count(*) from {{ source('raw', 'review_raw') }})        as raw_rows,
        (select count(*) from {{ ref('stg_review') }})                  as staging_rows,
        (select count(*) from {{ ref('fact_review') }})                 as fact_rows,
        (select sum(review_count) from {{ ref('mart_business_performance') }}) as mart_rows
)
select *
from counts
where raw_rows <> staging_rows
   or staging_rows <> fact_rows
   or fact_rows <> mart_rows