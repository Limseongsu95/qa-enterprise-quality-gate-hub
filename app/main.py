import base64
import hmac
import hashlib
import json
import os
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
    description="QA/SDET 포트폴리오용 엔터프라이즈 백엔드 (Auth, Commerce, Admin, Audit)",
)

SECRET_KEY = os.getenv("JWT_SECRET", "enterprise-qa-secret-key-2026")
STATIC_DIR = Path(__file__).resolve().parent / "static"
INDEX_FILE = STATIC_DIR / "index.html"

if STATIC_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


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
