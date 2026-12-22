import os
import random
import sqlite3
import time
from typing import Optional

from fastapi import HTTPException


def is_chaos_enabled() -> bool:
    return os.getenv("CHAOS_MODE", "false").lower() == "true"


def maybe_inject_fault(scenario: Optional[str] = None) -> None:
    """
    환경변수 CHAOS_MODE=true 이거나 요청 헤더 X-Chaos-Scenario가 전달되면
    의도적인 지연(latency) 또는 HTTP 500 장애를 주입합니다.
    """
    active = scenario or os.getenv("CHAOS_SCENARIO", "")
    if not active and not is_chaos_enabled():
        return

    mode = active.lower().strip()
    if mode == "latency":
        time.sleep(2.5)
    elif mode == "error_500":
        raise HTTPException(
            status_code=500,
            detail="[CHAOS] 의도적으로 주입된 서버 내부 오류 (HTTP 500)",
        )
    elif mode == "flaky" and random.random() < 0.35:
        raise HTTPException(
            status_code=503,
            detail="[CHAOS] 간헐적 서비스 일시 장애 시뮬레이션 (HTTP 503)",
        )


def inject_sql_defects(conn: sqlite3.Connection) -> dict:
    """
    11단계 SQL DQ(데이터 정합성) 검증 테스트를 위해
    의도적 결제 금액 불일치 & 중복 결제 레코드를 주입합니다.
    """
    injected = {"amount_mismatch": 0, "duplicate_payment": 0}
    first_order = conn.execute(
        "SELECT order_no, total_amount FROM orders ORDER BY id ASC LIMIT 1"
    ).fetchone()
    if not first_order:
        return injected

    order_no = first_order["order_no"]
    amount = first_order["total_amount"]

    # 1. 중복 결제 레코드 1건 주입
    conn.execute(
        "INSERT INTO payments (order_no, amount, method, status) VALUES (?, ?, 'CARD', 'SUCCESS')",
        (order_no, amount),
    )
    injected["duplicate_payment"] = 1

    # 2. 주문 금액과 결제 금액 불일치 주입
    conn.execute(
        "UPDATE orders SET total_amount = ? WHERE order_no = ?",
        (amount + 10000, order_no),
    )
    injected["amount_mismatch"] = 1

    conn.commit()
    return injected
