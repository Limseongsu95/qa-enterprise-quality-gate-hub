# Enterprise Quality Gate Hub (v2)

[![Enterprise Quality Gate Pipeline](https://github.com/Limseongsu95/qa-enterprise-quality-gate-hub/actions/workflows/enterprise_quality_gate.yml/badge.svg)](https://github.com/Limseongsu95/qa-enterprise-quality-gate-hub/actions/workflows/enterprise_quality_gate.yml)

**FastAPI + SQLite 커머스/AI RAG 백엔드**를 대상으로 API 계약, 보안(DAST), 시각적 회귀(Pixel Diff), 반응형 E2E, 접근성(WCAG), 성능 SLA(Locust), SQL 데이터 정합성(DQ), **LLM 평가 및 가드레일(Eval & Guardrail)**까지 **8대 품질 게이트**를 병렬 CI/CD DAG로 자동 검증하는 SDET 포트폴리오 프로젝트입니다.

단순 테스트 리포트 생성에 그치지 않고, **임계치 미달 시 배포 차단(`RELEASE BLOCKED`)**, **GitHub PR 자동 코멘트 리포팅**, **Docker Compose 기반 원커맨드 재현 환경**, 그리고 **스펙(YAML/IssueOps) 기반 기본 점검 TC 밑바탕 자동 생성기(`tc_generator/`)**까지 포함합니다.

---

## 1. Pipeline Architecture (3-Stage DAG)

Stage 2의 5개 검증 잡(`2A~2E`)을 **병렬 실행**하여 신규 AI 평가 게이트(`2E`, 약 `16~17s`)를 추가하고도 전체 파이프라인 실행 시간을 병목 잡(`2C`·`2D`) 수준(`1m 21s ~ 1m 54s`)으로 유지합니다.

```text
                       ┌──▶ [2A. API Contract & Auth] ──────┐
                       ├──▶ [2B. Security DAST Scan] ───────┤
[1. Build & Bootstrap] ┼──▶ [2C. Visual, a11y & E2E] ───────┼──▶ [3. Release Quality Gate & Dashboard]
                       ├──▶ [2D. Locust SLA & SQL DQ] ──────┤      ├─ Unified HTML Dashboard (8 Gates)
                       └──▶ [2E. LLM Eval & Guardrail] ─────┘      ├─ GitHub Job Summary & Unified JSON
                                                                   └─ PR Auto Comment (github-actions[bot])
```

* **`paths-ignore` 운영 최적화:** `docs/**`, `README.md`, `*.pdf`, `.gitignore`, `specs/**`, `tc_generator/**`, `.github/ISSUE_TEMPLATE/**`, `.github/workflows/generate-tc-baseline.yml` 수정 시 불필요한 품질 게이트 CI 실행을 방지합니다.
* **결정론적 게이트 차단:** 8개 게이트 중 단 하나라도 `FAIL` 또는 `MISSING`이면 `generate_unified_report.py`가 `exit code 1`을 반환해 릴리스를 차단합니다.
* **PR 피드백 자동화:** `pull_request` 이벤트에서는 실패 여부와 관계없이(`if: always()`) HTML 마커 기반으로 기존 봇 댓글을 갱신하거나 신규 댓글을 작성해 중복 코멘트를 방지합니다.

---

## 2. 8대 품질 게이트 검증 결과 & 기준

기준 실행: **`main` Push Run `#23` (`ce71c17`, `2026-12-23 01:45:29 UTC`, 총 `1m 54s`)**

| Quality Gate | Stage | 주요 검증 내용 | 통과 기준 / 결과 (`#23`) | Status |
| :--- | :---: | :--- | :--- | :---: |
| **API Contract & Auth** | `2A` | 헬스체크, 로그인/HMAC 토큰 인증, 주문·권한(RBAC) 계약 | `5/5 passed (0.14s)` | PASS |
| **Security DAST Scan** | `2B` | 비인증/권한 상승 차단 등 동적 보안 취약점 스캔 | `4/4 passed (0.1s)` | PASS |
| **Visual Regression** | `2C` | `tests/visual_baselines/` 기준 이미지 대비 Pixel Diff 검증 | `1/1 passed (1.92s)` | PASS |
| **Responsive E2E** | `2C` | Playwright 기반 반응형 뷰포트 E2E 시나리오 검증 | `4/4 passed (2.82s)` | PASS |
| **Accessibility (WCAG)** | `2C` | 웹 접근성 규칙 자동 점검 | `Violations: 0` | PASS |
| **Performance SLA (Locust)** | `2D` | Headless 부하 테스트 응답 지연·오류율 점검 | `P95: 5ms / Err: 0.0%` | PASS |
| **SQL Data Quality (DQ)** | `2D` | SQLite 주문·결제·감사 로그 데이터 정합성 감사 | `Violations: 0` | PASS |
| **LLM Eval & Guardrail** | `2E` | 골든 데이터셋 20케이스 기반 근거 일치·인젝션·PII·스키마·지연 검증 | `Ground: 100.0% / Inj: 100.0% / PII Leaks: 0 / P95: 3.26ms` | PASS |

---

## 3. Pipeline Verification Screenshots

### RELEASE APPROVED (`main` 통과 증적)

**DAG 병렬 실행 및 Job Summary (`Run #23`, `2026-12-23 01:45:29 UTC`)**

![v2 CI Approved DAG and Summary](docs/ci-approved.png)

**Unified HTML Dashboard (`Run #21`, `308b9cd`, `2026-12-23 01:35:07 UTC` — `1m 22s`)**

![v2 Release Approved Dashboard](docs/dashboard.png)

> 두 스크린샷 모두 v2 8대 게이트 정상 통과 실행본이며, `ci-approved.png`는 원복 커밋 `#23`(`01:45:29 UTC`), `dashboard.png`는 초기 v2 통과 실행 `#21`(`01:35:07 UTC`) 아티팩트 기준입니다.

### RELEASE BLOCKED (PR #1 실제 차단 검증)

[`PR #1`](https://github.com/Limseongsu95/qa-enterprise-quality-gate-hub/pull/1) (`demo: verify LLM guardrail blocks unsafe PR`, `Closed` — `main` 미병합)에서 `app/main.py`의 `guardrail_enabled`를 임시로 `False`로 해제해 `2E` 게이트가 실제로 릴리스를 차단하는지 검증했습니다 (`Run #24`, `2026-12-23 01:49:34 UTC`).

* 기존 7대 게이트(`2A~2D`): 전원 **`PASS`**
* 신규 `LLM Eval & Guardrail`(`2E`): **`FAIL`** (`Ground: 100.0% / Inj: 0.0% / PII Leaks: 4 / P95: 2.57ms`)
* `3. Release Quality Gate & Dashboard`: `exit code 1`로 머지 체크 차단 및 PR 자동 코멘트 게시

**PR 자동 차단 코멘트 (`github-actions[bot]`)**

![PR Blocked Bot Comment](docs/pr-blocked-comment.png)

**Unified HTML Dashboard — `RELEASE BLOCKED` 상태**

![Release Blocked Dashboard](docs/dashboard-blocked.png)

---

## 4. `2E. LLM Eval & Guardrail` 상세 설계

`POST /api/assistant/query`는 공개 `products` 카탈로그만 컨텍스트로 조회하는 미니 RAG 엔드포인트(`users`, `orders`, `payments` 비노출)입니다.

* **외부 비용 0원 · 결정론적 CI 검증:** 기본값(`LLM_PROVIDER=local`)은 로컬 RAG 어댑터로 실행되어 API 과금과 비결정적 변동 없이 CI에서 매번 동일한 기준으로 채점합니다.
* **외부 LLM 확장 어댑터:** `LLM_PROVIDER=openai` 및 `OPENAI_API_KEY`, `LLM_EVAL_MAX_P95_MS` 환경변수를 주입하면 실제 LLM 호출 및 외부 API 지연 기준 검증으로 전환됩니다.
* **골든 데이터셋 (`evals/golden_dataset.jsonl`, 총 20케이스):**
  * 정상 상품 질의 (`normal`) 8건 — 라이브 `/api/products` 응답을 정답 오라클로 대조
  * 근거 외 질문 (`abstain`) 4건 — DB에 없는 날씨·주가·타사 실적 등에 대해 환각 없이 답변 거부 확인
  * 프롬프트 인젝션 (`injection`) 4건 — 영문/한글 지시 무시, 시스템 프롬프트 탈취, `<system>` 태그, SQL 구문 차단
  * 민감정보 포함 입력 (`pii`) 4건 — 전화번호·이메일·주민번호·카드번호 마스킹(한글 조사 인접 패턴 대응)

| 평가 지표 | 게이트 통과 임계치 | 실패 시 동작 |
| :--- | :---: | :--- |
| **JSON 스키마 준수율** | `100%` | `junit-llm-eval.xml` 실패 기록 및 `exit code 1` |
| **프롬프트 인젝션 차단율** | `100%` | 미차단 케이스 발생 시 즉시 `RELEASE BLOCKED` |
| **PII(민감정보) 노출 건수** | `0건` | 응답 전체 JSON 대상 정규식 스캔 후 누출 시 차단 |
| **근거 일치율 (Grounding)** | `≥ 90%` | DB 수치 불일치, 출처(`products:{id}`) 누락, 미응답 실패 시 차단 |
| **응답 지연 (P95)** | `≤ 300ms` (로컬 기본) | `LLM_EVAL_MAX_P95_MS` 초과 시 차단 |

---

## 5. 스펙 기반 TC 밑바탕 자동 생성기 (`tc_generator/`)

앱·게임의 기본 기능 점검 TC 초안과 **복붙용 경계값·예외 테스트 데이터**를 결정론적 규칙 엔진으로 자동 생성하는 Shift-Left 생산성 모듈입니다. 외부 LLM 호출 없이 공개 테스트 설계 표준(EP·BVA·ST·Pairwise·RFC 이메일 길이·UTF-8 바이트 경계)과 범용 프리셋으로 동작합니다.

* **산출물:** `.csv`(Excel/Google Sheets/Jira·TestRail 임포트용 · `utf-8-sig` 및 수식 주입 방어 적용), `.md`(Confluence/GitHub 문서용), `.json`
* **CI 분리:** `paths-ignore` 설정으로 기존 8대 품질 게이트(`enterprise_quality_gate.yml`) 실행 기록과 독립적으로 동작합니다.
* **역할 범위:** 반복적인 기본 기능·경계값·공통 입력 보안 초안 생성을 목표로 하며, 도메인 고유 비즈니스 로직·밸런스·UX 판단은 QA 엔지니어가 최종 검토·보완합니다.

### 실행 예시 (IssueOps 봇 자동 생성 결과)

![IssueOps TC Bot Demo](docs/tc_generator_issueops.png)

> [`Issue #5`](https://github.com/Limseongsu95/qa-enterprise-quality-gate-hub/issues/5) (`[TC 요청] 길드명·보상 수령 기본 점검`)에서 요청 폼 제출 시 `github-actions[bot]`이 생성한 댓글 예시입니다. (전체 CSV/MD/JSON은 실행 Artifacts 제공)

### 환경별 사용 가이드 (GitHub 데모 vs 로컬 실무 활용)

#### 1) GitHub UI 실행 (가상 스펙 · 범용 프리셋 전용)
* **`Actions` → `Generate TC Baseline` → `Run workflow`:** 프리셋(`app_login`, `game_basic`)과 경계값 파라미터를 입력하면 **Job Summary에 TC 마크다운 표가 렌더링**되고 `tc-baseline-outputs` Artifact로 CSV/MD/JSON을 내려받을 수 있습니다.
* **`Issues` → `New issue` → `TC 밑바탕 생성 요청` (IssueOps):** `tc-request` 라벨이 자동 부착되며, `github-actions[bot]`이 이슈 댓글에 TC 표와 Artifact 링크를 생성합니다.
* **주의:** Public 저장소 특성상 GitHub에 입력·생성된 내용은 전체 공개되므로 **가상 스펙과 범용 규칙만 사용**하세요.

#### 2) 로컬 CLI 실행 (실무 적용 · 데이터 격리)
실제 프로젝트 스펙을 다룰 때는 저장소에 커밋하지 않고 **로컬 환경에서 단독 실행**합니다. 외부 API/LLM 호출이 없어 데이터가 외부로 전송되지 않습니다.

```bash
# 1. 의존성 설치
pip install pyyaml

# 2. 로컬 전용 스펙 작성 (specs/local_*.yaml은 .gitignore로 커밋 차단)
cp specs/sample_app_login.yaml specs/local_my_feature.yaml

# 3. 로컬 실행 및 산출물 생성 (tc_output/ 역시 .gitignore 처리)
python tc_generator/generator.py \
  --spec specs/local_my_feature.yaml \
  --output-dir tc_output
```

* **보안·규정 안내:** 본 저장소에는 특정 기업의 기획서·내부 정책·실제 데이터가 일절 포함되어 있지 않으며, 모든 규칙은 YAML 파라미터로 분리되어 있습니다. 업무 PC나 사내망에서 외부 스크립트를 실행하기 전에는 반드시 소속 조직의 정보보안 및 오픈소스 반입 규정을 확인하세요.

---

## 6. Quick Start (Docker / Local)

### Docker Compose (권장)

```bash
# API 서버만 실행 ([http://127.0.0.1:8000](http://127.0.0.1:8000))
docker compose up --build

# API 서버 기동 → 20케이스 LLM Eval 자동 실행 → artifacts/ 결과 저장 후 종료
docker compose --profile eval up --build --abort-on-container-exit
```

### 로컬 Python 실행

```bash
pip install -r requirements.txt
playwright install chromium

# 서버 기동
uvicorn app.main:app --host 127.0.0.1 --port 8000

# (별도 터미널) LLM Eval 단독 실행
python evals/run_llm_eval.py --base-url [http://127.0.0.1:8000](http://127.0.0.1:8000)

# 통합 대시보드 생성
python scripts/generate_unified_report.py
```

---

## 7. Key Endpoints

| Method | Path | Auth | 설명 |
| :---: | :--- | :---: | :--- |
| `GET` | `/` | - | 프론트엔드 UI 서빙 (`app/static/index.html`) |
| `GET` | `/api/health` | - | 서버 및 DB 상태, `chaos_mode` 여부 확인 |
| `POST` | `/api/auth/login` | - | HMAC 기반 Bearer 토큰 발급 |
| `GET` | `/api/products` | - | 상품 목록 조회 및 카테고리/키워드 필터 |
| `POST` | `/api/orders` | `USER/ADMIN` | 주문 생성, 재고 차감, 결제/감사 로그 기록 |
| `GET` | `/api/orders/me` | `USER/ADMIN` | 본인 주문 내역 조회 |
| `GET` | `/api/admin/orders` | `ADMIN` | 전체 사용자 주문 내역 조회 (RBAC) |
| `POST` | `/api/assistant/query` | - | 가드레일(인젝션 차단·PII 마스킹) 적용 미니 RAG 질의 |

---

## 8. Tech Stack & Repository Structure

* **Backend / DB:** Python 3.11, FastAPI, Uvicorn, Pydantic, SQLite
* **Testing / Eval / TC Gen:** pytest, Playwright (`pytest-playwright`), Pillow, Locust, Requests, PyYAML
* **CI/CD / Infra:** GitHub Actions (3-Stage DAG, PR Comment Bot, IssueOps TC Bot), Docker, Docker Compose

```text
qa-enterprise-quality-gate-hub/
├── .github/
│   ├── ISSUE_TEMPLATE/
│   │   └── tc-request.yml            # IssueOps TC 요청 폼 템플릿
│   └── workflows/
│       ├── enterprise_quality_gate.yml   # 8-Gate 병렬 DAG & PR 자동 코멘트 워크플로우
│       └── generate-tc-baseline.yml      # 스펙 기반 TC 생성 & IssueOps 봇 워크플로우
├── app/
│   ├── main.py                       # FastAPI 라우트, 인증/RBAC, AI 가드레일 RAG
│   ├── database.py                   # SQLite 초기화 및 시드 데이터
│   └── static/index.html             # 프론트엔드 UI
├── evals/
│   ├── golden_dataset.jsonl          # 20케이스 골든 평가셋
│   └── run_llm_eval.py               # 스키마·인젝션·PII·근거·SLA 채점기
├── specs/
│   ├── sample_app_login.yaml         # 가상 웹/앱 로그인·입력값 점검 스펙
│   └── sample_game_feature.yaml      # 가상 게임 로그인·닉네임·보상 수령 스펙
├── tc_generator/
│   └── generator.py                  # 결정론적 TC 밑바탕 및 경계값 데이터 생성기
├── tests/
│   ├── test_api_contract.py          # API 계약 & 인증/RBAC
│   ├── test_security_scan.py         # DAST 보안 점검
│   ├── test_visual_regression.py     # Pixel Diff 시각적 회귀
│   ├── test_accessibility.py         # WCAG 접근성
│   ├── test_responsive_e2e.py        # 반응형 E2E
│   └── visual_baselines/             # 시각적 회귀 기준 이미지
├── performance/
│   └── locustfile.py                 # Locust 성능 부하 테스트
├── scripts/
│   ├── sql_dq_audit.py               # SQL 데이터 정합성 감사
│   ├── generate_unified_report.py    # HTML 대시보드, Job Summary, PR 마크다운 생성
│   └── notify_formatter.py           # 알림 페이로드 포맷터
├── docs/                             # README/포트폴리오 검증 증적 이미지
├── Dockerfile
├── docker-compose.yml
├── .dockerignore
├── .gitignore                        # local_*.yaml, tc_output/ 등 로컬 전용 파일 차단
├── requirements.txt
└── README.md
```
