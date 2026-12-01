{% macro load_next_month(month=none) %}

    {% set q %}
        select to_char(dateadd(month, 1, to_date(max(batch_id) || '-01')), 'YYYY-MM')
        from yelp_db.raw.review_raw
        where batch_id <> 'history'
    {% endset %}

    {% set next_month = month if month else run_query(q).columns[0].values()[0] %}
    {% do log('Loading batch ' ~ next_month, info=True) %}

    {% set copy_sql %}
        copy into yelp_db.raw.review_raw (v, src_file, batch_id)
        from (
            select $1, metadata$filename,
                   regexp_substr(metadata$filename, '[0-9]{4}-[0-9]{2}')
            from @yelp_db.raw.yelp_stage/review/incoming/
        )
        pattern = '.*review_{{ next_month }}[.]json[.]gz'
        file_format = (format_name = 'yelp_db.raw.json_fmt')
    {% endset %}
    {% do run_query(copy_sql) %}

    {% set check_sql %}
        select count(*) from yelp_db.raw.review_raw where batch_id = '{{ next_month }}'
    {% endset %}
    {% set loaded = run_query(check_sql).columns[0].values()[0] %}

    {% if loaded == 0 %}
        {{ exceptions.raise_compiler_error('No rows loaded for batch ' ~ next_month ~ ': the feed is empty or the file is missing') }}
    {% endif %}

    {% do log('Loaded ' ~ loaded ~ ' rows for batch ' ~ next_month, info=True) %}

{% endmacro %}