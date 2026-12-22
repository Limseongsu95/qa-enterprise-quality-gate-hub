import json
import os
from pathlib import Path

from playwright.sync_api import Page

BASE_URL = os.getenv("BASE_URL", "http://127.0.0.1:8000")
REPORT_PATH = Path("artifacts/a11y_report.json")


def test_wcag_core_accessibility_audit(page: Page):
    """WCAG 2.1 핵심 접근성 기준(언어, 라벨, 버튼 이름, 시맨틱 랜드마크)을 자동 감사하고 JSON 리포트를 저장합니다."""
    page.goto(BASE_URL, wait_until="networkidle")

    audit = page.evaluate(
        """() => {
            const violations = [];

            // 1. html[lang] check
            const lang = document.documentElement.getAttribute("lang");
            if (!lang || !lang.trim()) {
                violations.push({
                    rule: "html-has-lang",
                    severity: "SERIOUS",
                    detail: "<html> 요소에 lang 속성이 누락되었습니다."
                });
            }

            // 2. Semantic landmarks check
            for (const tag of ["header", "main", "nav"]) {
                if (!document.querySelector(tag)) {
                    violations.push({
                        rule: "landmark-required",
                        severity: "MODERATE",
                        detail: `시맨틱 랜드마크 <${tag}> 요소가 존재하지 않습니다.`
                    });
                }
            }

            // 3. Form control label check
            const controls = document.querySelectorAll("input, select, textarea");
            controls.forEach((el) => {
                const id = el.getAttribute("id");
                const ariaLabel = el.getAttribute("aria-label");
                const hasLabel = id && document.querySelector(`label[for="${id}"]`);
                if (!hasLabel && (!ariaLabel || !ariaLabel.trim())) {
                    violations.push({
                        rule: "label-required",
                        severity: "CRITICAL",
                        detail: `입력 요소(${el.tagName}#${id || "no-id"})에 연결된 label 또는 aria-label이 없습니다.`
                    });
                }
            });

            // 4. Button accessible name check
            document.querySelectorAll("button").forEach((btn, idx) => {
                const text = (btn.innerText || "").trim();
                const aria = (btn.getAttribute("aria-label") || "").trim();
                if (!text && !aria) {
                    violations.push({
                        rule: "button-name",
                        severity: "CRITICAL",
                        detail: `버튼 #${idx + 1}에 텍스트 또는 aria-label이 없습니다.`
                    });
                }
            });

            // 5. Image alt check
            document.querySelectorAll("img").forEach((img, idx) => {
                if (!img.hasAttribute("alt")) {
                    violations.push({
                        rule: "image-alt",
                        severity: "SERIOUS",
                        detail: `이미지 #${idx + 1}(${img.getAttribute("src")})에 alt 속성이 누락되었습니다.`
                    });
                }
            });

            return {
                url: window.location.href,
                total_violations: violations.length,
                critical_count: violations.filter(v => v.severity === "CRITICAL").length,
                violations
            };
        }"""
    )

    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")

    assert audit["critical_count"] == 0, f"CRITICAL a11y violations found: {audit['violations']}"
    assert audit["total_violations"] == 0, f"Accessibility violations found: {audit['violations']}"
