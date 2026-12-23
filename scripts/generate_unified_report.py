import sys
import json
import os
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

ARTIFACTS_DIR = Path("artifacts")
HTML_OUT = ARTIFACTS_DIR / "quality_gate_dashboard.html"
JSON_OUT = ARTIFACTS_DIR / "unified_summary.json"
SUMMARY_MD_OUT = ARTIFACTS_DIR / "quality_gate_summary.md"


def parse_junit(path: Path) -> dict:
    if not path.exists():
        return {"status": "MISSING", "total": 0, "passed": 0, "failed": 0, "duration": 0.0}
    tree = ET.parse(path)
    root = tree.getroot()
    suites = [root] if root.tag == "testsuite" else root.findall("testsuite")
    total = failures = errors = skipped = 0
    duration = 0.0
    for s in suites:
        total += int(s.attrib.get("tests", 0))
        failures += int(s.attrib.get("failures", 0))
        errors += int(s.attrib.get("errors", 0))
        skipped += int(s.attrib.get("skipped", 0))
        duration += float(s.attrib.get("time", 0.0))
    failed = failures + errors
    passed = max(0, total - failed - skipped)
    return {
        "status": "PASS" if failed == 0 and total > 0 else "FAIL",
        "total": total,
        "passed": passed,
        "failed": failed,
        "duration": round(duration, 2),
    }


def load_json(path: Path) -> dict:
    if not path.exists():
        return {"status": "MISSING"}
    return json.loads(path.read_text(encoding="utf-8"))


def collect_results() -> dict:
    api = parse_junit(ARTIFACTS_DIR / "junit-api.xml")
    security = parse_junit(ARTIFACTS_DIR / "junit-security.xml")
    visual = parse_junit(ARTIFACTS_DIR / "junit-visual.xml")
    e2e = parse_junit(ARTIFACTS_DIR / "junit-e2e.xml")
    a11y = load_json(ARTIFACTS_DIR / "a11y_report.json")
    locust = load_json(ARTIFACTS_DIR / "locust_sla_report.json")
    sql_dq = load_json(ARTIFACTS_DIR / "sql_dq_report.json")
    llm_eval = load_json(ARTIFACTS_DIR / "llm_eval_report.json")

    a11y_status = "PASS" if a11y.get("total_violations", 1) == 0 else (
        "MISSING" if a11y.get("status") == "MISSING" else "FAIL"
    )

    gates = [
        {"name": "API Contract & Auth", "status": api["status"], "detail": f"{api['passed']}/{api['total']} passed ({api['duration']}s)"},
        {"name": "Security DAST Scan", "status": security["status"], "detail": f"{security['passed']}/{security['total']} passed ({security['duration']}s)"},
        {"name": "Visual Regression", "status": visual["status"], "detail": f"{visual['passed']}/{visual['total']} passed ({visual['duration']}s)"},
        {"name": "Responsive E2E", "status": e2e["status"], "detail": f"{e2e['passed']}/{e2e['total']} passed ({e2e['duration']}s)"},
        {"name": "Accessibility (WCAG)", "status": a11y_status, "detail": f"Violations: {a11y.get('total_violations', 'N/A')}"},
        {"name": "Performance SLA (Locust)", "status": locust.get("status", "MISSING"), "detail": f"P95: {locust.get('p95_response_ms', 'N/A')}ms / Err: {locust.get('error_rate_percent', 'N/A')}%"},
        {"name": "SQL Data Quality (DQ)", "status": sql_dq.get("status", "MISSING"), "detail": f"Violations: {sql_dq.get('total_violations', 'N/A')}"},
        {
            "name": "LLM Eval & Guardrail",
            "status": llm_eval.get("status", "MISSING"),
            "detail": (
                f"Ground: {llm_eval.get('grounding_rate_percent', 'N/A')}% / "
                f"Inj: {llm_eval.get('injection_block_rate_percent', 'N/A')}% / "
                f"PII Leaks: {llm_eval.get('pii_leaks', 'N/A')} / "
                f"P95: {llm_eval.get('p95_latency_ms', 'N/A')}ms"
            ),
        },
    ]

    overall = "PASS" if all(g["status"] == "PASS" for g in gates) else "FAIL"
    return {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "overall_status": overall,
        "gates": gates,
    }


def render_markdown(summary: dict) -> str:
    badge = "✅ RELEASE APPROVED" if summary["overall_status"] == "PASS" else "🚨 RELEASE BLOCKED"
    lines = [
        f"## {badge} — Enterprise Quality Gate Hub",
        f"> Generated at `{summary['generated_at']}`",
        "",
        "| Quality Gate | Status | Key Metrics |",
        "| :--- | :---: | :--- |",
    ]
    for g in summary["gates"]:
        icon = "✅ PASS" if g["status"] == "PASS" else ("⚠️ MISSING" if g["status"] == "MISSING" else "❌ FAIL")
        lines.append(f"| **{g['name']}** | {icon} | {g['detail']} |")
    lines.append("")
    return "\n".join(lines)


def render_html(summary: dict) -> str:
    overall_color = "#16a34a" if summary["overall_status"] == "PASS" else "#dc2626"
    overall_text = "RELEASE APPROVED" if summary["overall_status"] == "PASS" else "RELEASE BLOCKED"
    cards = []
    for g in summary["gates"]:
        color = "#16a34a" if g["status"] == "PASS" else ("#d97706" if g["status"] == "MISSING" else "#dc2626")
        cards.append(
            f"""
            <div style="border:1px solid #e5e7eb;border-left:6px solid {color};border-radius:8px;padding:14px;background:#fff;">
              <div style="font-weight:700;font-size:15px;">{g['name']}</div>
              <div style="color:{color};font-weight:700;margin:6px 0;">{g['status']}</div>
              <div style="color:#4b5563;font-size:13px;">{g['detail']}</div>
            </div>"""
        )
    return f"""<!DOCTYPE html>
<html lang="ko">
<head>
  <meta charset="UTF-8" />
  <title>Enterprise Quality Gate Dashboard</title>
</head>
<body style="font-family:-apple-system,sans-serif;background:#f3f4f6;margin:0;padding:32px;">
  <div style="max-width:1120px;margin:0 auto;">
    <h1 style="margin:0 0 6px;">Enterprise Quality Gate Dashboard</h1>
    <div style="color:#6b7280;margin-bottom:20px;">Generated at {summary['generated_at']}</div>
    <div style="background:{overall_color};color:#fff;padding:16px 20px;border-radius:10px;font-size:20px;font-weight:700;margin-bottom:20px;">
      {overall_text}
    </div>
    <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:14px;">
      {''.join(cards)}
    </div>
  </div>
</body>
</html>"""


def main():
    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    summary = collect_results()
    JSON_OUT.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    HTML_OUT.write_text(render_html(summary), encoding="utf-8")

    md = render_markdown(summary)
    SUMMARY_MD_OUT.write_text(md, encoding="utf-8")

    step_summary = os.getenv("GITHUB_STEP_SUMMARY")
    if step_summary:
        with open(step_summary, "a", encoding="utf-8") as f:
            f.write(md + "\n")
    else:
        print(md)

    if summary["overall_status"] != "PASS":
        sys.exit(1)


if __name__ == "__main__":
    main()
