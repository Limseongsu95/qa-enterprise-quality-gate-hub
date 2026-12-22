import json
from pathlib import Path

ARTIFACTS_DIR = Path("artifacts")
SUMMARY_PATH = ARTIFACTS_DIR / "unified_summary.json"
SLACK_OUT = ARTIFACTS_DIR / "slack_payload.json"
JIRA_OUT = ARTIFACTS_DIR / "jira_ticket_draft.md"


def build_slack_payload(summary: dict) -> dict:
    is_pass = summary["overall_status"] == "PASS"
    title = "✅ Quality Gate PASSED (배포 승인)" if is_pass else "🚨 Quality Gate BLOCKED (배포 차단)"
    fields = [
        f"*{'✅' if g['status'] == 'PASS' else '❌'} {g['name']}* — `{g['status']}` ({g['detail']})"
        for g in summary["gates"]
    ]
    return {
        "blocks": [
            {
                "type": "header",
                "text": {"type": "plain_text", "text": title},
            },
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f"*Generated:* `{summary['generated_at']}`\n\n" + "\n".join(fields),
                },
            },
        ]
    }


def build_jira_draft(summary: dict) -> str:
    failed_gates = [g for g in summary["gates"] if g["status"] != "PASS"]
    if not failed_gates:
        return (
            "# Jira Ticket Draft\n\n"
            "> ✅ 모든 Quality Gate가 통과하여 생성할 결함 티켓이 없습니다.\n"
        )

    lines = [
        "# [QA][Release Gate] 배포 차단 결함 자동 생성 티켓 초안",
        "",
        f"- **Issue Type:** Bug",
        f"- **Priority:** Critical (Release Blocker)",
        f"- **Detected At:** `{summary['generated_at']}`",
        f"- **Failed Gates Count:** `{len(failed_gates)}`",
        "",
        "## ❌ 실패한 Quality Gate 목록",
        "| Quality Gate | Status | Key Metrics |",
        "| :--- | :---: | :--- |",
    ]
    for g in failed_gates:
        lines.append(f"| **{g['name']}** | `{g['status']}` | {g['detail']} |")

    lines.extend(
        [
            "",
            "## 🔍 조치 가이드",
            "1. GitHub Actions 실행 페이지에서 `quality-gate-all-artifacts` 아티팩트를 다운로드하세요.",
            "2. `quality_gate_dashboard.html` 및 각 테스트별 JUnit/JSON 리포트로 실패 원인을 확인하세요.",
            "3. 수정 후 PR을 업데이트하여 Quality Gate를 재실행하세요.",
        ]
    )
    return "\n".join(lines) + "\n"


def main():
    if not SUMMARY_PATH.exists():
        print(f"Summary file not found: {SUMMARY_PATH}")
        return

    summary = json.loads(SUMMARY_PATH.read_text(encoding="utf-8"))
    SLACK_OUT.write_text(
        json.dumps(build_slack_payload(summary), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    JIRA_OUT.write_text(build_jira_draft(summary), encoding="utf-8")
    print(f"[Notify Formatter] Saved {SLACK_OUT} and {JIRA_OUT}")


if __name__ == "__main__":
    main()
