import time
import logging
from .database import execute_query
from .validator import validate_sql, sanitize_sql

logger = logging.getLogger(__name__)


class ExecutionResult:
    def __init__(self, rows: list, execution_time_ms: float, error: str | None = None):
        self.rows = rows
        self.execution_time_ms = execution_time_ms
        self.error = error

    @property
    def success(self) -> bool:
        return self.error is None


def run_query(sql: str) -> ExecutionResult:
    """
    Validate and execute a SQL query.
    Returns an ExecutionResult with rows, timing, and any error.
    """
    sql = sanitize_sql(sql)

    is_valid, validation_error = validate_sql(sql)
    if not is_valid:
        logger.warning("Query blocked by validator: %s | SQL: %s", validation_error, sql)
        return ExecutionResult(rows=[], execution_time_ms=0, error=validation_error)

    logger.info("Executing SQL: %s", sql)
    start = time.perf_counter()
    try:
        rows = execute_query(sql)
        elapsed_ms = (time.perf_counter() - start) * 1000
        logger.info("Query succeeded in %.2f ms — %d row(s) returned", elapsed_ms, len(rows))
        return ExecutionResult(rows=rows, execution_time_ms=elapsed_ms)
    except Exception as exc:
        elapsed_ms = (time.perf_counter() - start) * 1000
        logger.error("Query failed after %.2f ms: %s | SQL: %s", elapsed_ms, exc, sql)
        return ExecutionResult(rows=[], execution_time_ms=elapsed_ms, error=str(exc))
