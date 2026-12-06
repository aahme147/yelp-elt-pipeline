from types import SimpleNamespace as NS

from ai.generate import generate_sql


class FakeClient:
    def __init__(self, text=None, error=None):
        self.models = self
        self.text, self.error = text, error

    def generate_content(self, **kwargs):
        self.kwargs = kwargs
        if self.error:
            raise self.error
        usage = NS(prompt_token_count=900, candidates_token_count=30, thoughts_token_count=None)
        return NS(text=self.text, usage_metadata=usage)


def test_returns_sql_and_token_counts():
    client = FakeClient(text='{"sql": "SELECT 1"}')
    r = generate_sql("q", "SCHEMA TEXT", client=client)
    assert r.sql == "SELECT 1" and r.input_tokens == 900 and r.thinking_tokens == 0
    assert "SCHEMA TEXT" in client.kwargs["config"]["system_instruction"]


def test_empty_sql_means_cannot_answer():
    assert generate_sql("q", "", client=FakeClient(text='{"sql": ""}')).sql == ""


def test_errors_are_returned_not_raised():
    assert generate_sql("q", "", client=FakeClient(text="not json")).error
    assert "quota" in generate_sql("q", "", client=FakeClient(error=RuntimeError("quota"))).error