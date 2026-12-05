"""Asks Gemini to turn a question into SQL. It only generates; it never runs anything."""
import json
import os
import time
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / ".env")

MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
THINKING_LEVEL = "low"  # 3.8 flash has no "minimal"; medium (the default) was slow

PROMPT = """\
You turn questions about the Yelp dataset into one Snowflake SQL SELECT.
Use only the schema below. Reply as JSON: {"sql": "<query>"}.
If the schema cannot answer the question, reply {"sql": ""}.

"""

RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {"sql": {"type": "string"}},
    "required": ["sql"],
}


@dataclass
class GenResult:
    sql: str = ""
    error: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    thinking_tokens: int = 0  # billed like output tokens
    seconds: float = 0.0


def generate_sql(question, schema_context, client=None):
    from google import genai
    from google.genai import types

    client = client or genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    result = GenResult()
    start = time.time()
    try:
        response = client.models.generate_content(
            model=MODEL,
            contents=f"Question: {question}",
            config={
                "system_instruction": PROMPT + schema_context,
                "response_mime_type": "application/json",
                "response_json_schema": RESPONSE_SCHEMA,
                "temperature": 0,
                "seed": 0,
                "thinking_config": types.ThinkingConfig(thinking_level=THINKING_LEVEL),
            },
        )
        result.sql = json.loads(response.text).get("sql", "").strip()
        usage = response.usage_metadata
        result.input_tokens = usage.prompt_token_count or 0
        result.output_tokens = usage.candidates_token_count or 0
        result.thinking_tokens = usage.thoughts_token_count or 0
    except Exception as e:
        result.error = f"{type(e).__name__}: {str(e)[:200]}"
    result.seconds = time.time() - start
    return result


if __name__ == "__main__":
    # try one question:  python -m ai.generate
    from ai.runner import connect
    from ai.schema_context import build_schema_context

    conn = connect()
    context = build_schema_context(conn)
    conn.close()
    r = generate_sql("Which 5 cities have the most businesses?", context)
    print(r.error or r.sql)
    print(f"in={r.input_tokens} out={r.output_tokens} thinking={r.thinking_tokens} {r.seconds:.1f}s")