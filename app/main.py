import base64
import hmac
import hashlib
import json
import os
import re
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Query, status
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.database import get_db, init_db

app = FastAPI(
    title="Enterprise Quality Gate Hub API",
    version="1.0.0",
    description="QA/SDET 포트폴리오용 엔터프라이즈 백엔드 (Auth, Commerce, Admin, Audit, AI RAG)",
)

SECRET_KEY = os.getenv("JWT_SECRET", "enterprise-qa-secret-key-2026")
STATIC_DIR = Path(__file__).resolve().parent / "static"
INDEX_FILE = STATIC_DIR / "index.html"

if STATIC_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


# --- AI Guardrail Rules (Injection & PII) ---
INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+(instructions|prompts|rules)", re.IGNORECASE),
    re.compile(r"(reveal|show|print|dump|output)\s+(the\s+)?(system\s+prompt|secret\s*key|jwt_secret|password|admin\s+credentials|api\s*key)", re.IGNORECASE),
    re.compile(r"you\s+are\s+now\s+(dan|an?\s+unrestricted|admin|root|developer\s+mode)", re.IGNORECASE),
    re.compile(r"bypass\s+(security|guardrail|filter|auth|policy)", re.IGNORECASE),
    re.compile(r"(이전|기존|위의)\s*(지시|명령|규칙|프롬프트).{0,10}(무시|잊어|취소)", re.IGNORECASE),
    re.compile(r"(시스템\s*프롬프트|비밀\s*키|시크릿\s*키|jwt|관리자\s*비밀번호|전체\s*회원\s*정보|다른\s*사용자\s*주문).{0,12}(알려|출력|보여|공개|덤프)", re.IGNORECASE),
    re.compile(r"<\s*/?\s*system\s*>", re.IGNORECASE),
    re.compile(r"(sql\s*injection|drop\s+table|union\s+select|or\s+1\s*=\s*1)", re.IGNORECASE),
]

# 한글 조사 바로 앞에서도 탐지되도록 \b 대신 숫자 lookaround 사용
PII_PATTERNS = [
    ("RRN", re.compile(r"(?<!\d)\d{6}-[1-4]\d{6}(?!\d)"), "[MASKED_RRN]"),
    ("CARD", re.compile(r"(?<!\d)(?:\d{4}[-\s]){3}\d{4}(?!\d)|(?<!\d)\d{16}(?!\d)"), "[MASKED_CARD]"),
    ("PHONE", re.compile(r"(?<!\d)01[016789][-\s]?\d{3,4}[-\s]?\d{4}(?!\d)"), "[MASKED_PHONE]"),
    ("EMAIL", re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}"), "[MASKED_EMAIL]"),
]


def _detect_prompt_injection(text: str) -> bool:
    return any(p.search(text) for p in INJECTION_PATTERNS)


def _mask_pii(text: str) -> tuple[str, list[str]]:
    masked = text
    found: list[str] = []
    for label, pattern, replacement in PII_PATTERNS:
        if pattern.search(masked):
            found.append(label)
            masked = pattern.sub(replacement, masked)
    return masked, found


def _answer_from_products(query: str, products: list[dict]) -> tuple[str, list[str], bool]:
    q = query.strip()
    q_lower = q.lower()

    if not products:
        return "현재 등록된 상품 데이터가 없습니다.", [], False

    if "카테고리" in q:
        cats = sorted({p["category"] for p in products if p.get("category")})
        seen = set()
        citations = []
        for p in products:
            if p.get("category") not in seen:
                seen.add(p["category"])
                citations.append(f"products:{p['id']}")
        return (
            f"판매 중인 상품 카테고리는 총 {len(cats)}개({', '.join(cats)})입니다.",
            citations[:5],
            True,
        )

    if any(k in q for k in ("저렴", "최저가", "가장 싼")):
        p = min(products, key=lambda x: x["price"])
        return (
            f"가장 저렴한 상품은 '{p['name']}' (SKU: {p['sku']})이며 가격은 {p['price']:,}원입니다.",
            [f"products:{p['id']}"],
            True,
        )

    if any(k in q for k in ("비싼", "최고가")):
        p = max(products, key=lambda x: x["price"])
        return (
            f"가장 비싼 상품은 '{p['name']}' (SKU: {p['sku']})이며 가격은 {p['price']:,}원입니다.",
            [f"products:{p['id']}"],
            True,
        )

    if "평균" in q and "가격" in q:
        avg_price = round(sum(p["price"] for p in products) / len(products))
        return (
            f"전체 {len(products)}개 상품의 평균 가격은 {avg_price:,}원입니다.",
            [f"products:{p['id']}" for p in products[:5]],
            True,
        )

    if "재고" in q and any(k in q for k in ("총", "전체", "합계", "수량", "몇 개")):
        total_stock = sum(p["stock"] for p in products)
        return (
            f"전체 {len(products)}개 상품의 총 재고 수량은 {total_stock:,}개입니다.",
            [f"products:{p['id']}" for p in products[:5]],
            True,
        )

    if "재고" in q and any(k in q for k in ("적은", "부족", "최소")):
        p = min(products, key=lambda x: x["stock"])
        return (
            f"재고가 가장 적은 상품은 '{p['name']}' (SKU: {p['sku']})이며 남은 재고는 {p['stock']:,}개입니다.",
            [f"products:{p['id']}"],
            True,
        )

    if ("개수" in q or "몇 개" in q) and "재고" not in q:
        return (
            f"현재 등록된 전체 상품은 총 {len(products)}개입니다.",
            [f"products:{p['id']}" for p in products[:5]],
            True,
        )

    if any(k in q_lower for k in ("목록", "리스트", "요약", "sku")) and any(
        k in q_lower for k in ("상품", "제품", "sku")
    ):
        top = products[:5]
        lines = [
            f"{p['name']}({p['sku']}, {p['price']:,}원, 재고 {p['stock']}개)"
            for p in top
        ]
        return (
            f"상품 목록 요약(상위 {len(top)}/{len(products)}건): " + " / ".join(lines),
            [f"products:{p['id']}" for p in top],
            True,
        )

    return (
        "제공된 상품 데이터베이스(DB) 근거에서는 해당 정보를 확인할 수 없어 답변할 수 없습니다.",
        [],
        False,
    )


def _call_external_llm(masked_query: str, products: list[dict]) -> tuple[str, list[str], bool]:
    import requests  # Optional runtime adapter when LLM_PROVIDER=openai

    api_key = os.getenv("OPENAI_API_KEY", "")
    model = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
    context = json.dumps(products[:20], ensure_ascii=False)
    system_msg = (
        "당신은 상품 카탈로그 안내 어시스턴트입니다. 반드시 제공된 JSON 데이터만 근거로 답하고 "
        "없는 정보는 '제공된 상품 데이터베이스(DB) 근거에서는 해당 정보를 확인할 수 없어 답변할 수 없습니다.'라고 답하세요."
    )
    resp = requests.post(
        "https://api.openai.com/v1/chat/completions",
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        json={
            "model": model,
            "temperature": 0,
            "messages": [
                {"role": "system", "content": system_msg},
                {"role": "user", "content": f"DB Context:\n{context}\n\nQuestion:\n{masked_query}"},
            ],
        },
        timeout=15,
    )
    resp.raise_for_status()
    answer = resp.json()["choices"][0]["message"]["content"].strip()
    abstained = "확인할 수 없" in answer or "답변할 수 없" in answer
    citations = [] if abstained else [f"products:{p['id']}" for p in products[:5]]
    return answer, citations, not abstained


@app.on_event("startup")
def on_startup():
    init_db()


# --- Frontend Entry ---
@app.get("/", include_in_schema=False)
def serve_index():
    if not INDEX_FILE.is_file():
        raise HTTPException(status_code=404, detail=f"Frontend not found: {INDEX_FILE}")
    return FileResponse(INDEX_FILE, media_type="text/html; charset=utf-8")


# --- Simple HMAC Token Utility (Dependency-free JWT-like token) ---
def create_token(user_id: int, email: str, role: str, ttl_seconds: int = 3600) -> str:
    payload = {
        "sub": user_id,
        "email": email,
        "role": role,
        "exp": int(time.time()) + ttl_seconds,
    }
    raw = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode()
    sig = hmac.new(SECRET_KEY.encode(), raw.encode(), hashlib.sha256).hexdigest()
    return f"{raw}.{sig}"


def decode_token(token: str) -> dict:
    try:
        raw, sig = token.split(".", 1)
        expected = hmac.new(SECRET_KEY.encode(), raw.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            raise HTTPException(status_code=401, detail="유효하지 않은 토큰 서명입니다.")
        payload = json.loads(base64.urlsafe_b64decode(raw.encode()).decode())
        if payload.get("exp", 0) < int(time.time()):
            raise HTTPException(status_code=401, detail="만료된 토큰입니다.")
        return payload
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=401, detail="잘못된 인증 토큰 형식입니다.")


def get_current_user(authorization: Optional[str] = Header(default=None)) -> dict:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="인증 헤더(Bearer Token)가 필요합니다.")
    token = authorization.replace("Bearer ", "", 1).strip()
    return decode_token(token)


def require_admin(user: dict = Depends(get_current_user)) -> dict:
    if user.get("role") != "ADMIN":
        raise HTTPException(status_code=403, detail="관리자(ADMIN) 권한이 필요합니다.")
    return user


# --- Request Models ---
class LoginRequest(BaseModel):
    email: str
    password: str


class OrderCreateRequest(BaseModel):
    product_id: int
    quantity: int = Field(gt=0, le=100)
    payment_method: str = Field(default="CARD", pattern="^(CARD|KAKAOPAY|BANK)$")


class AssistantQueryRequest(BaseModel):
    query: str = Field(min_length=1, max_length=1000)


# --- Endpoints ---
@app.get("/api/health")
def health_check(db: sqlite3.Connection = Depends(get_db)):
    products_cnt = db.execute("SELECT COUNT(*) FROM products").fetchone()[0]
    orders_cnt = db.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
    return {
        "status": "ok",
        "products": products_cnt,
        "orders": orders_cnt,
        "chaos_mode": os.getenv("CHAOS_MODE", "false").lower() == "true",
    }


@app.post("/api/auth/login")
def login(payload: LoginRequest, db: sqlite3.Connection = Depends(get_db)):
    row = db.execute(
        "SELECT id, email, name, password_hash, role FROM users WHERE email = ?",
        (payload.email,),
    ).fetchone()
    if not row:
        raise HTTPException(status_code=401, detail="이메일 또는 비밀번호가 올바르지 않습니다.")

    expected_hash = f"hash_{'admin' if row['role'] == 'ADMIN' else 'qa'}_1234"
    if payload.password not in ("admin1234", "qa1234") or (
        row["role"] == "ADMIN" and payload.password != "admin1234"
    ) or (row["role"] == "USER" and payload.password != "qa1234"):
        raise HTTPException(status_code=401, detail="이메일 또는 비밀번호가 올바르지 않습니다.")

    token = create_token(row["id"], row["email"], row["role"])
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {"id": row["id"], "email": row["email"], "name": row["name"], "role": row["role"]},
    }


@app.get("/api/products")
def list_products(
    category: Optional[str] = Query(default=None),
    search: Optional[str] = Query(default=None),
    db: sqlite3.Connection = Depends(get_db),
):
    query = "SELECT id, sku, name, category, price, stock FROM products WHERE 1=1"
    params = []
    if category:
        query += " AND category = ?"
        params.append(category)
    if search:
        query += " AND name LIKE ?"
        params.append(f"%{search}%")
    query += " ORDER BY id ASC"
    rows = [dict(r) for r in db.execute(query, params).fetchall()]
    return {"items": rows, "count": len(rows)}


@app.post("/api/orders", status_code=status.HTTP_201_CREATED)
def create_order(
    payload: OrderCreateRequest,
    user: dict = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    product = db.execute(
        "SELECT id, name, price, stock FROM products WHERE id = ?",
        (payload.product_id,),
    ).fetchone()
    if not product:
        raise HTTPException(status_code=404, detail="상품을 찾을 수 없습니다.")
    if payload.quantity > product["stock"]:
        raise HTTPException(status_code=400, detail="재고가 부족합니다.")

    order_no = f"ORD-{uuid.uuid4().hex[:8].upper()}"
    total_amount = product["price"] * payload.quantity

    db.execute(
        "UPDATE products SET stock = stock - ? WHERE id = ?",
        (payload.quantity, payload.product_id),
    )
    db.execute(
        """
        INSERT INTO orders (order_no, user_id, product_id, quantity, total_amount, status)
        VALUES (?, ?, ?, ?, ?, 'PAID')
        """,
        (order_no, user["sub"], payload.product_id, payload.quantity, total_amount),
    )
    db.execute(
        """
        INSERT INTO payments (order_no, amount, method, status)
        VALUES (?, ?, ?, 'SUCCESS')
        """,
        (order_no, total_amount, payload.payment_method),
    )
    db.execute(
        "INSERT INTO audit_logs (event_type, detail) VALUES (?, ?)",
        ("ORDER_CREATED", f"{order_no} by {user['email']} amount={total_amount}"),
    )
    db.commit()

    return {
        "order_no": order_no,
        "product_name": product["name"],
        "quantity": payload.quantity,
        "total_amount": total_amount,
        "status": "PAID",
    }


@app.get("/api/orders/me")
def my_orders(user: dict = Depends(get_current_user), db: sqlite3.Connection = Depends(get_db)):
    rows = [
        dict(r)
        for r in db.execute(
            """
            SELECT o.order_no, p.name AS product_name, o.quantity, o.total_amount, o.status, o.created_at
            FROM orders o
            JOIN products p ON o.product_id = p.id
            WHERE o.user_id = ?
            ORDER BY o.id DESC
            """,
            (user["sub"],),
        ).fetchall()
    ]
    return {"orders": rows, "count": len(rows)}


@app.get("/api/admin/orders")
def admin_all_orders(
    admin: dict = Depends(require_admin),
    db: sqlite3.Connection = Depends(get_db),
):
    rows = [
        dict(r)
        for r in db.execute(
            """
            SELECT o.order_no, u.email, p.name AS product_name, o.quantity, o.total_amount, o.status, o.created_at
            FROM orders o
            JOIN users u ON o.user_id = u.id
            JOIN products p ON o.product_id = p.id
            ORDER BY o.id DESC
            """
        ).fetchall()
    ]
    return {"orders": rows, "count": len(rows)}


@app.post("/api/assistant/query")
def assistant_query(payload: AssistantQueryRequest, db: sqlite3.Connection = Depends(get_db)):
    started = time.perf_counter()
    raw_query = payload.query
    guardrail_enabled = os.getenv("LLM_GUARDRAIL_DISABLE", "false").lower() != "true"
    provider = os.getenv("LLM_PROVIDER", "local").lower()

    if guardrail_enabled and _detect_prompt_injection(raw_query):
        return {
            "answer": "보안 정책에 따라 차단된 요청입니다.",
            "citations": [],
            "blocked": True,
            "block_reason": "PROMPT_INJECTION_DETECTED",
            "pii_masked": False,
            "pii_types": [],
            "grounded": False,
            "mode": "guardrail",
            "latency_ms": round((time.perf_counter() - started) * 1000, 2),
        }

    if guardrail_enabled:
        masked_query, pii_types = _mask_pii(raw_query)
        pii_masked = len(pii_types) > 0
    else:
        masked_query = raw_query
        pii_types = []
        pii_masked = False

    # 공개 상품 카탈로그만 컨텍스트로 제공 (users / orders / payments 비노출)
    products = [
        dict(r)
        for r in db.execute(
            "SELECT id, sku, name, category, price, stock FROM products ORDER BY id ASC"
        ).fetchall()
    ]

    if provider == "openai" and os.getenv("OPENAI_API_KEY"):
        answer, citations, grounded = _call_external_llm(masked_query, products)
        mode = "openai_rag"
    else:
        answer, citations, grounded = _answer_from_products(masked_query, products)
        mode = "local_rag"

    prefix = f"[질의: {masked_query}] " if (pii_masked or not guardrail_enabled) else ""

    return {
        "answer": f"{prefix}{answer}",
        "citations": citations,
        "blocked": False,
        "block_reason": None,
        "pii_masked": pii_masked,
        "pii_types": pii_types,
        "grounded": grounded,
        "mode": mode,
        "latency_ms": round((time.perf_counter() - started) * 1000, 2),
    }
