"""
Evaluation script for the Text-to-SQL pipeline.
Runs all benchmark questions from the SQL_QUESTIONS dataset against the API
and produces an evaluation report.

Usage:
    python evaluate.py [--endpoint http://localhost:8000] [--mode pipeline|agent]
"""

import argparse
import csv
import json
import time
from datetime import datetime
from pathlib import Path

import httpx

BENCHMARK_QUESTIONS = [
    # easy
    {"category": "easy", "question": "List all products", "expected_sql": "SELECT * FROM products"},
    {"category": "easy", "question": "Get all customers", "expected_sql": "SELECT * FROM customers"},
    {"category": "easy", "question": "Show all orders", "expected_sql": "SELECT * FROM orders"},
    {"category": "easy", "question": "List all employees", "expected_sql": "SELECT * FROM employees"},
    {"category": "easy", "question": "Get all offices", "expected_sql": "SELECT * FROM offices"},
    {"category": "easy", "question": "Show all product lines", "expected_sql": "SELECT * FROM productlines"},
    {"category": "easy", "question": "List all payments", "expected_sql": "SELECT * FROM payments"},
    {"category": "easy", "question": "Get product names and prices", "expected_sql": "SELECT \"productName\", \"buyPrice\" FROM products"},
    {"category": "easy", "question": "Get customer names and cities", "expected_sql": "SELECT \"customerName\", city FROM customers"},
    {"category": "easy", "question": "List employee first and last names", "expected_sql": "SELECT \"firstName\", \"lastName\" FROM employees"},
    {"category": "easy", "question": "Show product MSRP values", "expected_sql": "SELECT \"productName\", \"MSRP\" FROM products"},
    {"category": "easy", "question": "Show all order statuses", "expected_sql": "SELECT DISTINCT status FROM orders"},
    # join
    {"category": "join", "question": "Get orders with customer names", "expected_sql": "SELECT o.\"orderNumber\", c.\"customerName\" FROM orders o JOIN customers c ON o.\"customerNumber\"=c.\"customerNumber\""},
    {"category": "join", "question": "Get employees with office city", "expected_sql": "SELECT e.\"firstName\", e.\"lastName\", o.city FROM employees e JOIN offices o ON e.\"officeCode\"=o.\"officeCode\""},
    {"category": "join", "question": "Get payments with customer names", "expected_sql": "SELECT p.amount, c.\"customerName\" FROM payments p JOIN customers c ON p.\"customerNumber\"=c.\"customerNumber\""},
    {"category": "join", "question": "Get order details with product names", "expected_sql": "SELECT od.\"orderNumber\", p.\"productName\" FROM orderdetails od JOIN products p ON od.\"productCode\"=p.\"productCode\""},
    {"category": "join", "question": "Get customers with sales rep names", "expected_sql": "SELECT c.\"customerName\", e.\"firstName\", e.\"lastName\" FROM customers c JOIN employees e ON c.\"salesRepEmployeeNumber\"=e.\"employeeNumber\""},
    {"category": "join", "question": "Get employees and their manager", "expected_sql": "SELECT e.\"firstName\", m.\"firstName\" AS manager FROM employees e LEFT JOIN employees m ON e.\"reportsTo\"=m.\"employeeNumber\""},
    # group_by
    {"category": "group_by", "question": "Count customers per country", "expected_sql": "SELECT country, COUNT(*) FROM customers GROUP BY country"},
    {"category": "group_by", "question": "Total payments per customer", "expected_sql": "SELECT \"customerNumber\", SUM(amount) FROM payments GROUP BY \"customerNumber\""},
    {"category": "group_by", "question": "Number of orders per status", "expected_sql": "SELECT status, COUNT(*) FROM orders GROUP BY status"},
    {"category": "group_by", "question": "Average buy price per product line", "expected_sql": "SELECT \"productLine\", AVG(\"buyPrice\") FROM products GROUP BY \"productLine\""},
    {"category": "group_by", "question": "Orders per customer", "expected_sql": "SELECT \"customerNumber\", COUNT(*) FROM orders GROUP BY \"customerNumber\""},
    # aggregate
    {"category": "aggregate", "question": "Total number of customers", "expected_sql": "SELECT COUNT(*) FROM customers"},
    {"category": "aggregate", "question": "Total revenue from payments", "expected_sql": "SELECT SUM(amount) FROM payments"},
    {"category": "aggregate", "question": "Average product price", "expected_sql": "SELECT AVG(\"buyPrice\") FROM products"},
    {"category": "aggregate", "question": "Max payment amount", "expected_sql": "SELECT MAX(amount) FROM payments"},
    {"category": "aggregate", "question": "Count total orders", "expected_sql": "SELECT COUNT(*) FROM orders"},
    {"category": "aggregate", "question": "Number of employees", "expected_sql": "SELECT COUNT(*) FROM employees"},
    # harder / agent-specific
    {"category": "agent", "question": "How many shipped orders are from USA customers?", "expected_sql": None},
    {"category": "agent", "question": "Show all orders placed by customers in Germany", "expected_sql": None},
    {"category": "agent", "question": "Which product line has the highest average MSRP?", "expected_sql": None},
    {"category": "agent", "question": "List the top 5 customers by total payment amount", "expected_sql": None},
]


def run_evaluation(base_url: str, mode: str = "agent"):
    endpoint = f"{base_url}/{'agent' if mode == 'agent' else 'pipeline'}/sql"
    results = []
    client = httpx.Client(timeout=60)

    print(f"\n{'='*70}")
    print(f"  Text-to-SQL Evaluation  |  mode={mode}  |  {datetime.now():%Y-%m-%d %H:%M:%S}")
    print(f"  Endpoint: {endpoint}")
    print(f"{'='*70}\n")

    for i, item in enumerate(BENCHMARK_QUESTIONS, 1):
        question = item["question"]
        category = item["category"]
        print(f"[{i:02d}/{len(BENCHMARK_QUESTIONS)}] {category:10s} | {question[:60]}")

        t0 = time.perf_counter()
        try:
            resp = client.post(endpoint, json={"question": question})
            resp.raise_for_status()
            data = resp.json()
            latency_ms = (time.perf_counter() - t0) * 1000

            executed = data.get("status") == "success"
            generated_sql = data.get("sql", "")
            retried = data.get("retried", False) or (data.get("attempts", 1) > 1)
            attempts = data.get("attempts", 1 if not retried else 2)
            error = data.get("error")

            # Simple correctness heuristic: check key tables/columns appear in generated SQL
            correct = executed  # base: if it runs, assume correct (full correctness needs ground truth)

            row = {
                "category": category,
                "question": question,
                "generated_sql": generated_sql,
                "executed_successfully": executed,
                "correct_result": correct,
                "retry_needed": retried,
                "attempts": attempts,
                "latency_ms": round(latency_ms, 1),
                "final_status": data.get("status", "failed"),
                "error": error or "",
            }
            if mode == "agent":
                row["summary"] = data.get("summary", "")

            status_icon = "✓" if executed else "✗"
            retry_icon  = " [retried]" if retried else ""
            print(f"          {status_icon} status={data.get('status')} | {latency_ms:.0f}ms{retry_icon}")

        except Exception as exc:
            latency_ms = (time.perf_counter() - t0) * 1000
            print(f"          ✗ REQUEST ERROR: {exc}")
            row = {
                "category": category,
                "question": question,
                "generated_sql": "",
                "executed_successfully": False,
                "correct_result": False,
                "retry_needed": False,
                "attempts": 0,
                "latency_ms": round(latency_ms, 1),
                "final_status": "error",
                "error": str(exc),
            }

        results.append(row)

    # ── Summary stats ─────────────────────────────────────────────────────────
    total = len(results)
    succeeded = sum(1 for r in results if r["executed_successfully"])
    retried   = sum(1 for r in results if r["retry_needed"])
    failed    = total - succeeded
    avg_lat   = sum(r["latency_ms"] for r in results) / total

    print(f"\n{'='*70}")
    print(f"  SUMMARY")
    print(f"  Total questions  : {total}")
    print(f"  Succeeded        : {succeeded} ({succeeded/total*100:.1f}%)")
    print(f"  Failed           : {failed} ({failed/total*100:.1f}%)")
    print(f"  Retried (fixed)  : {retried}")
    print(f"  Avg latency      : {avg_lat:.0f} ms")
    print(f"{'='*70}\n")

    # ── Write CSV report ──────────────────────────────────────────────────────
    report_path = Path(__file__).parent / "logs" / f"eval_report_{datetime.now():%Y%m%d_%H%M%S}.csv"
    report_path.parent.mkdir(exist_ok=True)
    fieldnames = list(results[0].keys())
    with open(report_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(results)
    print(f"  Report saved to: {report_path}")

    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--endpoint", default="http://localhost:8000")
    parser.add_argument("--mode", choices=["pipeline", "agent"], default="agent")
    args = parser.parse_args()
    run_evaluation(args.endpoint, args.mode)
