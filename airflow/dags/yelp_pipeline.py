from datetime import datetime
from airflow.sdk import DAG
from airflow.providers.standard.operators.bash import BashOperator
from datetime import datetime, timedelta

DBT = "/home/airflow/dbt_venv/bin/dbt"
DBT_ARGS = "--profiles-dir /opt/airflow/dbt_profiles --project-dir /opt/airflow/yelp"
default_args = {
    "retries": 2,
    "retry_delay": timedelta(minutes=2),
}
with DAG(
    dag_id="yelp_pipeline",
    start_date=datetime(2026, 1, 1),
    schedule="@daily",
    max_active_runs=1,
    catchup=False,
    default_args=default_args,
) as dag:

    load_next_month = BashOperator(
        task_id="load_next_month",
        bash_command=f"{DBT} run-operation load_next_month {DBT_ARGS}",
    )

    dbt_build_staging = BashOperator(
        task_id="dbt_build_staging",
        bash_command=f"{DBT} build --select stg_review fact_review --exclude tag:reconcile {DBT_ARGS}",
    )

    dbt_snapshot = BashOperator(
        task_id="dbt_snapshot",
        bash_command=f"{DBT} snapshot {DBT_ARGS}",
    )

    dbt_build_marts = BashOperator(
        task_id="dbt_build_marts",
        bash_command=f"{DBT} build --select marts --exclude tag:reconcile {DBT_ARGS}",
    )

    reconcile_counts = BashOperator(
        task_id="reconcile_counts",
        bash_command=f"{DBT} test --select tag:reconcile {DBT_ARGS}",
        retries=0,
    )

    load_next_month >> dbt_build_staging >> dbt_snapshot >> dbt_build_marts >> reconcile_counts