from ai import runner
from ai.runner import run_query, session_problem


class FakeCursor:
    description = [("N",)]

    def __init__(self, executed):
        self.executed = executed

    def execute(self, sql):
        self.executed.append(sql)

    def fetchall(self):
        return [(5,)]

    def close(self):
        pass


class FakeConn:
    def __init__(self):
        self.executed = []

    def cursor(self):
        return FakeCursor(self.executed)


def test_good_query_runs_with_a_limit(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "AUDIT_LOG", tmp_path / "audit.jsonl")
    conn = FakeConn()
    result = run_query(conn, "SELECT COUNT(*) FROM dim_business", question="q")
    assert result.ok and result.rows == [(5,)]
    assert "LIMIT 100" in conn.executed[0].upper()


def test_blocked_query_never_reaches_snowflake(tmp_path, monkeypatch):
    log = tmp_path / "audit.jsonl"
    monkeypatch.setattr(runner, "AUDIT_LOG", log)
    conn = FakeConn()
    result = run_query(conn, "DROP TABLE dim_business")
    assert not result.ok and result.stage == "guard"
    assert conn.executed == []
    assert len(log.read_text().splitlines()) == 1


def test_session_must_have_only_the_reader_role():
    assert session_problem("AI_READER_ROLE", '{"roles":"","value":""}') is None
    assert session_problem("AI_READER_ROLE", '{"roles":"DBT_ROLE","value":"ALL"}')
    assert session_problem("DBT_ROLE", '{"roles":""}')
    assert session_problem("AI_READER_ROLE", None)