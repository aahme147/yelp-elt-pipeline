{{ config(tags=['reconcile']) }}
with raw_totals as (
    select count(*) as n,
           sum(try_to_double(v:stars::string)) as stars_sum,
           sum(try_to_number(v:useful::string)) as useful_sum
    from {{ source('raw', 'review_raw') }}
),
fact_totals as (
    select count(*) as n, sum(stars) as stars_sum, sum(useful_votes) as useful_sum
    from {{ ref('fact_review') }}
),
missing as (
    select count(*) as n
    from {{ source('raw', 'review_raw') }} r
    where not exists (
        select 1 from {{ ref('fact_review') }} f where f.review_id = r.v:review_id::string
    )
)
select *
from raw_totals, fact_totals f, missing m
where raw_totals.stars_sum <> f.stars_sum
   or raw_totals.useful_sum <> f.useful_sum
   or m.n > 0