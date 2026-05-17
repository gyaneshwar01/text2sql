"""
Text-to-SQL Agent  —  Tasks 3 & 4
==================================
Task 3: POST /pipeline/sql   — text-to-SQL pipeline (1 retry)
Task 4: POST /agent/sql      — agentic SQL system   (3 retries + summarization)
"""

import json
import logging
import os
import time
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from .executor import run_query
from .sql_generator import decompose_question, generate_sql, fix_sql, summarize_result

# ─────────────────────────── Logging setup ────────────────────────────────────
LOG_DIR = Path(__file__).parent / "logs"  # src/logs/
LOG_DIR.mkdir(exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler(LOG_DIR / "agent.log", encoding="utf-8"),
    ],
)
logger = logging.getLogger("main")

app = FastAPI(
    title="Text-to-SQL Agent",
    description="Tasks 3 & 4 — LLM-powered SQL pipeline with retry and agentic self-correction",
    version="1.0.0",
)


# ─────────────────────────── Request / Response models ────────────────────────
class QuestionRequest(BaseModel):
    question: str


class PipelineResponse(BaseModel):
    question: str
    sql: str
    result: list
    status: str
    error: str | None = None
    retried: bool = False
    execution_time_ms: float = 0.0


class AgentResponse(BaseModel):
    sql: str
    result: object          # scalar or list
    summary: str
    status: str
    attempts: int = 1
    error: str | None = None


# ─────────────────────────── Helpers ──────────────────────────────────────────
def _log_event(event: dict):
    """Append a structured JSON log entry to the JSONL event log."""
    entry = {"ts": datetime.utcnow().isoformat(), **event}
    with open(LOG_DIR / "events.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, default=str) + "\n")


def _scalar_result(rows: list):
    """If the result is a single-cell table, unwrap it to a scalar."""
    if len(rows) == 1 and len(rows[0]) == 1:
        return list(rows[0].values())[0]
    return rows


# ─────────────────────────── Task 3: Pipeline ─────────────────────────────────
@app.post("/pipeline/sql", response_model=PipelineResponse, tags=["Task 3"])
async def pipeline_sql(req: QuestionRequest):
    """
    Text-to-SQL pipeline (Task 3).
    Steps: decompose → generate SQL → execute → (1 retry on failure) → return results.
    """
    question = req.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="question must not be empty")

    logger.info("=== [PIPELINE] New request: %s", question)
    _log_event({"endpoint": "/pipeline/sql", "question": question})

    # Step 1: Decompose
    t0 = time.perf_counter()
    decomposition = decompose_question(question)
    _log_event({"step": "decompose", "decomposition": decomposition})

    # Step 2: Generate SQL
    sql = generate_sql(question, decomposition)
    _log_event({"step": "generate_sql", "sql": sql})

    # Step 3: Execute
    result = run_query(sql)
    _log_event({"step": "execute", "success": result.success, "rows": len(result.rows), "time_ms": result.execution_time_ms})

    retried = False

    # Step 5 (Task 3 allows 1 retry): Fix and retry on failure
    if not result.success:
        logger.info("[PIPELINE] Execution failed, attempting 1 retry fix...")
        fixed_sql = fix_sql(question, sql, result.error)
        _log_event({"step": "fix_sql_attempt_1", "fixed_sql": fixed_sql})

        result = run_query(fixed_sql)
        _log_event({"step": "execute_retry", "success": result.success, "rows": len(result.rows)})
        sql = fixed_sql
        retried = True

    total_ms = (time.perf_counter() - t0) * 1000

    if result.success:
        logger.info("[PIPELINE] Completed successfully in %.1f ms", total_ms)
        return PipelineResponse(
            question=question,
            sql=sql,
            result=result.rows,
            status="success",
            retried=retried,
            execution_time_ms=result.execution_time_ms,
        )
    else:
        logger.error("[PIPELINE] All attempts failed: %s", result.error)
        _log_event({"step": "final_failure", "error": result.error})
        return PipelineResponse(
            question=question,
            sql=sql,
            result=[],
            status="failed",
            error=result.error,
            retried=retried,
            execution_time_ms=result.execution_time_ms,
        )


# ─────────────────────────── Task 4: SQL Agent ────────────────────────────────
MAX_RETRIES = 3


@app.post("/agent/sql", response_model=AgentResponse, tags=["Task 4"])
async def agent_sql(req: QuestionRequest):
    """
    Agentic SQL system (Task 4).
    Steps: decompose → generate SQL → execute → self-correct up to 3 times → summarize.
    """
    question = req.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="question must not be empty")

    logger.info("=== [AGENT] New request: %s", question)
    _log_event({"endpoint": "/agent/sql", "question": question})

    # Step 1: Understand query
    decomposition = decompose_question(question)
    _log_event({"step": "decompose", "decomposition": decomposition})
    logger.info("[AGENT] Decomposition complete: intent=%s, tables=%s",
                decomposition.get("intent"), decomposition.get("tables"))

    # Step 2: Generate SQL
    sql = generate_sql(question, decomposition)
    _log_event({"step": "generate_sql", "sql": sql})

    attempt = 1
    last_error = None

    while attempt <= MAX_RETRIES:
        logger.info("[AGENT] Attempt %d/%d — executing SQL", attempt, MAX_RETRIES)

        # Step 3: Execute
        t_exec = time.perf_counter()
        result = run_query(sql)
        exec_ms = (time.perf_counter() - t_exec) * 1000
        _log_event({
            "step": f"execute_attempt_{attempt}",
            "success": result.success,
            "rows": len(result.rows),
            "execution_time_ms": round(exec_ms, 2),
        })
        logger.info("[AGENT] Attempt %d — success=%s, time=%.2f ms", attempt, result.success, exec_ms)

        if result.success:
            break

        # Step 4: Error handling — fix and retry
        last_error = result.error
        if attempt < MAX_RETRIES:
            logger.info("[AGENT] Error on attempt %d: %s — requesting fix...", attempt, last_error)
            sql = fix_sql(question, sql, last_error)
            _log_event({"step": f"fix_sql_attempt_{attempt}", "fixed_sql": sql, "original_error": last_error})
        attempt += 1

    # Step 5: Final output
    if result.success:
        scalar = _scalar_result(result.rows)
        summary = summarize_result(question, sql, result.rows)
        _log_event({"step": "summary", "summary": summary})
        logger.info("[AGENT] Done — %d attempt(s), success", attempt)
        return AgentResponse(
            sql=sql,
            result=scalar,
            summary=summary,
            status="success",
            attempts=attempt,
        )
    else:
        logger.error("[AGENT] All %d attempts failed. Last error: %s", MAX_RETRIES, last_error)
        _log_event({"step": "all_retries_exhausted", "error": last_error})
        return AgentResponse(
            sql=sql,
            result=[],
            summary="Unable to answer the question after multiple attempts.",
            status="failed",
            attempts=attempt - 1,
            error=last_error,
        )


# ─────────────────────────── Health check ─────────────────────────────────────
@app.get("/health", tags=["Utility"])
async def health():
    return {"status": "ok"}
