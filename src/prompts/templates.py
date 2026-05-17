DECOMPOSE_PROMPT = """\
You are a SQL analyst. Given a natural language question about a sales database, extract the query structure.

{schema}

Respond with ONLY a JSON object (no markdown, no explanation) with these exact keys:
{{
  "intent": "<short description of what the query should do>",
  "tables": ["<table1>", "<table2>"],
  "columns": ["<table.column or aggregate>"],
  "filters": ["<condition>"] or [],
  "joins": ["<tableA.col = tableB.col>"] or [],
  "aggregation": "<GROUP BY clause fragment>" or null
}}

Question: {question}
"""

GENERATE_SQL_PROMPT = """\
You are an expert PostgreSQL query writer.

{schema}

Given this structured decomposition, write a single valid SELECT query.

Decomposition:
{decomposition}

Original question: {question}

Rules:
- Use double-quoted identifiers exactly as in the schema.
- Only SELECT is allowed.
- Return ONLY the raw SQL query — no markdown, no explanation, no semicolons.
"""

FIX_SQL_PROMPT = """\
You are an expert PostgreSQL debugger.

{schema}

A SQL query failed with this error:
{error}

Failed query:
{sql}

Original question: {question}

Fix the query. Return ONLY the corrected raw SQL — no markdown, no explanation, no semicolons.
"""

SUMMARIZE_PROMPT = """\
You are a helpful data assistant. Convert a SQL result into a clear, concise natural language summary.

Original question: {question}
SQL query used: {sql}
Result (JSON): {result}

Write 1-2 sentences summarizing the result. Be specific with numbers.
"""
