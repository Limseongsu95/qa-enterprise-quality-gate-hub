import json
import sqlite3
import sys
from pathlib import Path

DB_PATH = Path("data/quality_gate.db")
REPORT_PATH = Path("artifacts/sql_dq_report.json")

RULES = [
    {
        "rule_id": "DQ-01",
        "name": "Duplicate SUCCESS Payments",
        "severity": "CRITICAL",
        "sql": """
            SELECT order_no, COUNT(*) AS payment_count, SUM(amount) AS total_paid
            FROM payments
            WHERE status = 'SUCCESS'
            GROUP BY order_no
            HAVING COUNT(*) > 1
        """,
    },
    {
        "rule_id": "DQ-02",
        "name": "Order vs Payment Amount Mismatch",
        "severity": "CRITICAL",
        "sql": """
            SELECT
                o.order_no,
                o.total_amount AS order_amount,
                COALESCE(SUM(p.amount), 0) AS paid_amount
            FROM orders o
            LEFT JOIN payments p ON o.order_no = p.order_no AND p.status = 'SUCCESS'
            GROUP BY o.order_no, o.total_amount
            HAVING o.total_amount != COALESCE(SUM(p.amount), 0)
        """,
    },
    {
        "rule_id": "DQ-03",
        "name": "Orphan Payment Records",
        "severity": "MAJOR",
        "sql": """
            SELECT p.id, p.order_no, p.amount
            FROM payments p
            LEFT JOIN orders o ON p.order_no = o.order_no
            WHERE o.order_no IS NULL
        """,
    },
    {
        "rule_id": "DQ-04",
        "name": "Negative Product Stock",
        "severity": "CRITICAL",
        "sql": """
            SELECT id, sku, name, stock
            FROM products
            WHERE stock < 0
        """,
    },
]


def run_audit(db_path: Path = DB_PATH) -> dict:
    if not db_path.exists():
        return {
            "status": "SKIPPED",
            "reason": f"Database not found: {db_path}",
            "total_violations": 0,
            "rules": [],
        }

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row

    results = []
    total_violations = 0
    critical_violations = 0

    for rule in RULES:
        rows = [dict(r) for r in conn.execute(rule["sql"]).fetchall()]
        count = len(rows)
        total_violations += count
        if rule["severity"] == "CRITICAL":
            critical_violations += count
        results.append(
            {
                "rule_id": rule["rule_id"],
                "name": rule["name"],
                "severity": rule["severity"],
                "violation_count": count,
                "status": "PASS" if count == 0 else "FAIL",
                "sample_rows": rows[:10],
            }
        )

    conn.close()
    status = "PASS" if total_violations == 0 else "FAIL"
    return {
        "status": status,
        "total_violations": total_violations,
        "critical_violations": critical_violations,
        "rules": results,
    }


def main():
    report = run_audit(DB_PATH)
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[SQL DQ Audit] Status: {report['status']} | Violations: {report['total_violations']}")
    if report["status"] == "FAIL":
        sys.exit(1)


if __name__ == "__main__":
    main()
