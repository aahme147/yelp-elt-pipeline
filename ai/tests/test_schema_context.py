from ai.schema_context import NOTES, build_schema_context


class Cur:
    def execute(self, sql):
        pass

    def fetchall(self):
        return [("DIM_BUSINESS", "BUSINESS_ID", "TEXT")]

    def close(self):
        pass


class Conn:
    def cursor(self):
        return Cur()


def test_notes_can_be_left_out():
    assert NOTES in build_schema_context(Conn())
    without = build_schema_context(Conn(), notes=False)
    assert NOTES not in without
    assert "TABLE dim_business (business_id text)" in without