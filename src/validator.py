import re

BLOCKED_KEYWORDS = {
    "DELETE", "DROP", "UPDATE", "INSERT", "TRUNCATE",
    "ALTER", "CREATE", "REPLACE", "MERGE", "EXEC",
    "EXECUTE", "GRANT", "REVOKE", "CALL",
}


def validate_sql(sql: str) -> tuple[bool, str]:
    """
    Validate that the SQL is safe to execute.
    Returns (is_valid, error_message).
    """
    sql_upper = sql.upper().strip()

    # Must start with SELECT
    if not sql_upper.startswith("SELECT"):
        return False, "Only SELECT queries are allowed. Query must begin with SELECT."

    # Check for blocked keywords (word-boundary aware)
    for keyword in BLOCKED_KEYWORDS:
        pattern = r'\b' + keyword + r'\b'
        if re.search(pattern, sql_upper):
            return False, f"Blocked keyword detected: {keyword}. Only SELECT queries are permitted."

    # Block SQL comments that could hide injections
    if "--" in sql or "/*" in sql:
        return False, "SQL comments are not allowed in queries."

    # Block multiple statements
    # Strip string literals first to avoid false positives on semicolons in strings
    stripped = re.sub(r"'[^']*'", "''", sql)
    if ";" in stripped.rstrip(";"):  # allow trailing semicolon only
        return False, "Multiple SQL statements are not allowed."

    return True, ""


def sanitize_sql(sql: str) -> str:
    """Strip trailing semicolons and whitespace."""
    return sql.strip().rstrip(";").strip()
