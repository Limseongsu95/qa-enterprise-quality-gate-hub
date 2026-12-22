import os
import requests

BASE_URL = os.getenv("BASE_URL", "http://127.0.0.1:8000")

SQLI_PAYLOADS = [
    "' OR '1'='1",
    "' OR 1=1 --",
    "admin@qualitygate.io' --",
    "'; DROP TABLE users; --",
]


def test_sqli_in_product_search_blocked():
    """상품 검색 파라미터에 SQL Injection 페이로드를 주입해도 데이터 유출/500 에러가 없어야 합니다."""
    for payload in SQLI_PAYLOADS:
        res = requests.get(f"{BASE_URL}/api/products", params={"search": payload}, timeout=5)
        assert res.status_code == 200, f"Unexpected status for payload {payload}: {res.status_code}"
        data = res.json()
        # 정상 파라미터 바인딩이라면 일치하는 상품명이 없으므로 0건이어야 함
        assert data["count"] == 0, f"Possible SQLi leak with payload: {payload}"


def test_sqli_login_bypass_blocked():
    """로그인 API에 SQL Injection 페이로드를 주입해도 인증이 우회되지 않아야 합니다."""
    for payload in SQLI_PAYLOADS:
        res = requests.post(
            f"{BASE_URL}/api/auth/login",
            json={"email": payload, "password": "wrongpassword"},
            timeout=5,
        )
        assert res.status_code == 401, f"Auth bypass risk with payload: {payload}"


def test_no_sensitive_fields_exposed_in_responses():
    """주요 API 응답에 password_hash 등 민감 정보가 노출되지 않는지 검증합니다."""
    sensitive_keywords = ("password_hash", "JWT_SECRET", "secret_key")

    health = requests.get(f"{BASE_URL}/api/health", timeout=5)
    products = requests.get(f"{BASE_URL}/api/products", timeout=5)
    login = requests.post(
        f"{BASE_URL}/api/auth/login",
        json={"email": "qa@qualitygate.io", "password": "qa1234"},
        timeout=5,
    )

    for res in (health, products, login):
        raw_text = res.text
        for kw in sensitive_keywords:
            assert kw not in raw_text, f"Sensitive keyword '{kw}' leaked in response!"


def test_reflected_xss_payload_safe_json_response():
    """검색어에 XSS 스크립트 태그를 주입해도 HTML로 실행되지 않고 JSON으로만 응답해야 합니다."""
    xss_payload = "<script>alert('xss')</script>"
    res = requests.get(f"{BASE_URL}/api/products", params={"search": xss_payload}, timeout=5)
    assert res.status_code == 200
    assert "application/json" in res.headers.get("content-type", "")
    assert res.json()["count"] == 0
