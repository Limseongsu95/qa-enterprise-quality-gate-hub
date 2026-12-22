# Enterprise Quality Gate Hub

<strong>배포 전 종합 품질 게이트(Release Quality Gate)</strong>를 단일 저장소에서 구현한 풀스택 QA/SDET 포트폴리오입니다.  
FastAPI + SQLite 백엔드와 반응형·다크모드·접근성 지원 프론트엔드를 대상으로 <strong>API 계약, 보안(DAST), 시각적 회귀(Pixel Diff), 웹 접근성(WCAG), 반응형 E2E, 성능 부하(Locust SLA), SQL 데이터 정합성(3자 대사)</strong>을 GitHub Actions의 <strong>3-Stage DAG 병렬 파이프라인</strong>으로 자동 검증합니다.

### CI/CD Pipeline Execution (3-Stage DAG)
<img src="docs/ci-approved.png" alt="Enterprise Quality Gate Pipeline" width="100%" />

### Unified Quality Gate Dashboard
<img src="docs/dashboard.png" alt="Unified Quality Gate Dashboard" width="100%" />

## 🏗️ CI/CD Pipeline Architecture (DAG)

```text
                       ┌──▶ [2A. API Contract & Auth] ──────┐
                       ├──▶ [2B. Security DAST Scan] ───────┤
[1. Build & Bootstrap] ┼──▶ [2C. Visual, a11y & E2E] ───────┼──▶ [3. Release Quality Gate & Dashboard]
                       └──▶ [2D. Locust SLA & SQL DQ] ──────┘      (HTML 대시보드 + Job Summary +
                                                                    Jira 티켓 초안 / Slack 페이로드)
```
