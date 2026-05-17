import json
import logging
import re
import httpx

from .database import SCHEMA_CONTEXT
from .prompts.templates import DECOMPOSE_PROMPT, GENERATE_SQL_PROMPT, FIX_SQL_PROMPT, SUMMARIZE_PROMPT

logger = logging.getLogger(__name__)

ANTHROPIC_API_URL = "https://api.anthropic.com/v1/messages"
MODEL = "claude-sonnet-4-20250514"
MAX_TOKENS = 1024


def _call_claude(prompt: str) -> str:
    """Call the Anthropic API and return the text response."""
    payload = {
        "model": MODEL,
        "max_tokens": MAX_TOKENS,
        "messages": [{"role": "user", "content": prompt}],
    }
    headers = {"Content-Type": "application/json"}
    response = httpx.post(ANTHROPIC_API_URL, json=payload, headers=headers, timeout=30)
    response.raise_for_status()
    data = response.json()
    return data["content"][0]["text"].strip()


def decompose_question(question: str) -> dict:
    """
    Step 1: Use Claude to extract structured decomposition from a NL question.
    Returns a dict with intent, tables, columns, filters, joins, aggregation.
    """
    prompt = DECOMPOSE_PROMPT.format(schema=SCHEMA_CONTEXT, question=question)
    logger.info("[DECOMPOSE] Sending question to Claude: %s", question)
    raw = _call_claude(prompt)
    logger.info("[DECOMPOSE] Raw response: %s", raw)

    # Strip any accidental markdown fences
    clean = re.sub(r"```(?:json)?|```", "", raw).strip()
    try:
        decomposition = json.loads(clean)
    except json.JSONDecodeError:
        logger.warning("[DECOMPOSE] Failed to parse JSON, using fallback decomposition")
        decomposition = {
            "intent": question,
            "tables": [],
            "columns": ["*"],
            "filters": [],
            "joins": [],
            "aggregation": None,
        }
    return decomposition


def generate_sql(question: str, decomposition: dict) -> str:
    """
    Step 2: Use Claude to generate SQL from the structured decomposition.
    Returns a raw SQL string.
    """
    decomp_str = json.dumps(decomposition, indent=2)
    prompt = GENERATE_SQL_PROMPT.format(
        schema=SCHEMA_CONTEXT,
        decomposition=decomp_str,
        question=question,
    )
    logger.info("[GENERATE_SQL] Generating SQL for: %s", question)
    raw = _call_claude(prompt)
    # Strip markdown code fences if Claude wrapped it
    sql = re.sub(r"```(?:sql)?|```", "", raw).strip().rstrip(";")
    logger.info("[GENERATE_SQL] Generated SQL: %s", sql)
    return sql


def fix_sql(question: str, failed_sql: str, error: str) -> str:
    """
    Step 3 (retry): Ask Claude to fix a broken query given the DB error.
    Returns a corrected SQL string.
    """
    prompt = FIX_SQL_PROMPT.format(
        schema=SCHEMA_CONTEXT,
        error=error,
        sql=failed_sql,
        question=question,
    )
    logger.info("[FIX_SQL] Attempting fix. Error was: %s", error)
    raw = _call_claude(prompt)
    sql = re.sub(r"```(?:sql)?|```", "", raw).strip().rstrip(";")
    logger.info("[FIX_SQL] Fixed SQL: %s", sql)
    return sql


def summarize_result(question: str, sql: str, result: list[dict]) -> str:
    """
    Step 5: Convert SQL result rows into a natural language summary.
    """
    # Truncate very large results for the summary prompt
    sample = result[:20]
    result_str = json.dumps(sample, default=str)
    prompt = SUMMARIZE_PROMPT.format(
        question=question,
        sql=sql,
        result=result_str,
    )
    logger.info("[SUMMARIZE] Generating summary for %d row(s)", len(result))
    return _call_claude(prompt)
