# Text-to-SQL Agent

An LLM-powered Text-to-SQL system built with **FastAPI** and **Claude (Anthropic API)**. Takes a natural language question, decomposes it into a structured query plan, generates and executes SQL against PostgreSQL, self-corrects on failure, and returns both the raw result and a natural language summary.

Built across two tasks:
- **Task 3** — Text-to-SQL pipeline with 1 retry
- **Task 4** — Agentic SQL system with up to 3 self-correction retries

---

## Project Structure

```
.
├── .env.example              # Environment variable template
├── .gitignore
├── Dockerfile
├── docker-compose.yml        # Spins up Postgres + API together
├── requirements.txt
├── seed.sql                  # Database schema + data (classicmodels)
└── src/
    ├── main.py               # FastAPI app — both endpoints live here
    ├── database.py           # DB connection, execute_query(), SCHEMA_CONTEXT
    ├── sql_generator.py      # LLM prompt chain: decompose → generate → fix → summarize
    ├── executor.py           # run_query() with timing and error capture
    ├── validator.py          # Blocks unsafe SQL before it reaches the DB
    ├── evaluate.py           # Benchmark runner — tests all questions, writes CSV report
    ├── prompts/
    │   └── templates.py      # All LLM prompt templates (editable without touching logic)
    └── logs/                 # Runtime logs (git-ignored)
        ├── agent.log         # Human-readable log stream
        ├── events.jsonl      # Structured per-step event log
        └── eval_report_*.csv # Evaluation reports
```

---

## Quickstart

### 1. Clone and configure

```bash
git clone <repo>
cd sql-agent

cp .env.example .env
# Edit .env — add your ANTHROPIC_API_KEY and DB credentials
```

### 2. Start with Docker (recommended)

```bash
docker compose up --build
```

This starts a Postgres container (auto-seeded with `seed.sql`) and the API on port `8000`. The `.env` file is loaded automatically.

### 3. Start without Docker

```bash
# Create and seed the database first
createdb classicmodels
psql classicmodels < seed.sql

# Install dependencies
pip install -r requirements.txt

# Run
uvicorn src.main:app --reload
```

Interactive API docs: **http://localhost:8000/docs**

---

## API Reference

### `POST /pipeline/sql` — Task 3

Text-to-SQL pipeline. Decomposes the question, generates SQL, executes it, and retries once on failure.

**Request**
```json
{
  "question": "Show all orders placed by customers in Germany"
}
```

**Response**
```json
{
  "question": "Show all orders placed by customers in Germany",
  "sql": "SELECT o.\"orderNumber\", c.\"customerName\" FROM orders o JOIN customers c ON o.\"customerNumber\" = c.\"customerNumber\" WHERE c.country = 'Germany'",
  "result": [
    { "orderNumber": 10111, "customerName": "Blauer See Auto" },
    ...
  ],
  "status": "success",
  "retried": false,
  "execution_time_ms": 38.4
}
```

---

### `POST /agent/sql` — Task 4

Agentic SQL system. Same pipeline, but retries up to 3 times and returns a natural language summary of the result.

**Request**
```json
{
  "question": "How many shipped orders are from USA customers?"
}
```

**Response**
```json
{
  "sql": "SELECT COUNT(*) FROM orders o JOIN customers c ON o.\"customerNumber\" = c.\"customerNumber\" WHERE o.status = 'Shipped' AND c.country = 'USA'",
  "result": 46,
  "summary": "There are 46 shipped orders from customers located in the USA.",
  "status": "success",
  "attempts": 1
}
```

**Failure response** (all retries exhausted)
```json
{
  "sql": "...",
  "result": [],
  "summary": "Unable to answer the question after multiple attempts.",
  "status": "failed",
  "attempts": 3,
  "error": "column \"xyz\" does not exist"
}
```

---

## Architecture

The system uses a **4-step prompt chain**, with each LLM call doing one focused job:

```
Natural Language Question
         │
         ▼
  ┌─────────────┐
  │  DECOMPOSE  │  Claude extracts: intent, tables, columns,
  │   (Step 1)  │  filters, joins, aggregation → JSON
  └──────┬──────┘
         │
         ▼
  ┌─────────────┐
  │ GENERATE SQL│  Claude writes a SELECT query from the
  │   (Step 2)  │  decomposition + schema context
  └──────┬──────┘
         │
         ▼
  ┌─────────────┐
  │   EXECUTE   │  Validator gate → PostgreSQL
  │   (Step 3)  │
  └──────┬──────┘
         │
    ┌────┴────┐
    │         │
  success   failure
    │         │
    │    ┌────▼────┐
    │    │ FIX SQL │  DB error sent back to Claude
    │    │ (Step 4)│  → corrected SQL → retry Step 3
    │    └────┬────┘  (max 1 retry for Task 3, 3 for Task 4)
    │         │
    └────┬────┘
         │
         ▼
  ┌─────────────┐
  │  SUMMARIZE  │  Claude converts rows into a plain
  │   (Step 5)  │  English sentence (Task 4 only)
  └─────────────┘
```

### Why decompose before generating SQL?

Splitting into two LLM calls forces the model to plan first — identify which tables, joins, and filters are needed — before writing SQL. This significantly reduces hallucinated column names compared to single-prompt approaches, because the model has already committed to a valid structure.

### Schema injection

The full PostgreSQL schema (table names, column names, types, FK relationships, and casing rules) is injected into every LLM prompt via `SCHEMA_CONTEXT` in `database.py`. The schema includes a reminder that all identifiers must be double-quoted — e.g. `"productName"`, `"orderNumber"` — which is the most common source of errors in generated SQL.

### Safe SQL validation

Every generated query passes through `validator.py` before touching the database:

- Must begin with `SELECT`
- Word-boundary regex blocks `DELETE`, `DROP`, `UPDATE`, `INSERT`, `TRUNCATE`, `ALTER`, and others
- SQL comments (`--`, `/*`) are blocked as an injection vector
- Multiple statements (`;` mid-query) are rejected

### Self-correction

When Postgres returns an error (e.g. `relation "vendors" does not exist` or `column "price" does not exist`), the exact error message is sent back to Claude via `FIX_SQL_PROMPT`. The model uses the error to correct the table or column name and returns a new query, which is validated and executed again.

### Logging

Two log outputs run in parallel:

| File | Format | Use |
|------|--------|-----|
| `src/logs/agent.log` | Plain text | Readable stream for development |
| `src/logs/events.jsonl` | Newline-delimited JSON | Per-step events for metrics |

Every request logs: decomposition output, generated SQL, execution time, retry events, and summaries.

---

## Evaluation

Run the benchmark against all questions from the Task 2 dataset:

```bash
# Against Task 4 agent endpoint (default)
python src/evaluate.py --endpoint http://localhost:8000 --mode agent

# Against Task 3 pipeline endpoint
python src/evaluate.py --mode pipeline
```

A CSV report is written to `src/logs/eval_report_<timestamp>.csv` with these columns:

| Column | Description |
|--------|-------------|
| `category` | easy / join / group_by / aggregate / agent |
| `question` | Natural language input |
| `generated_sql` | SQL produced by the system |
| `executed_successfully` | Whether Postgres accepted and ran it |
| `correct_result` | Whether the result matches expected output |
| `retry_needed` | Whether a fix was required |
| `attempts` | Total LLM+execution attempts |
| `latency_ms` | End-to-end request time |
| `final_status` | `success` or `failed` |
| `summary` | Natural language summary (agent mode only) |

### Example output table

| Question | Generated SQL | Executed | Correct | Retry | Status |
|----------|--------------|----------|---------|-------|--------|
| Count customers in USA | `SELECT COUNT(*) FROM customers WHERE country = 'USA'` | ✓ | ✓ | No | Success |
| Min buy price per vendor | `SELECT "productVendor", MIN("buyPrice") FROM vendors ...` | ✗ | — | Yes → Fixed | Success |
| Orders from Germany | `SELECT ... WHERE c.country = 'Germany'` | ✓ | ✓ | No | Success |

---

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `ANTHROPIC_API_KEY` | — | **Required.** Your Anthropic API key |
| `DB_HOST` | `localhost` | Postgres host |
| `DB_PORT` | `5432` | Postgres port |
| `DB_NAME` | `classicmodels` | Database name |
| `DB_USER` | `postgres` | Postgres user |
| `DB_PASSWORD` | `postgres` | Postgres password |

---

## Database Schema

The `classicmodels` database contains 8 tables:

```
productlines ──< products >──< orderdetails >──< orders >──< customers >──< payments
                                                                 │
offices ──< employees >──────────────────────────────────────────┘
               └── reportsTo (self-join)
```

Tables: `productlines`, `products`, `offices`, `employees`, `customers`, `payments`, `orders`, `orderdetails`
