import os
import requests

BASE_URL = os.getenv("BASE_URL", "http://127.0.0.1:8000")


def _login(email: str, password: str) -> dict:
    res = requests.post(
        f"{BASE_URL}/api/auth/login",
        json={"email": email, "password": password},
        timeout=5,
    )
    assert res.status_code == 200, f"Login failed: {res.text}"
    return res.json()


def test_health_and_openapi_contract():
    """헬스체크 응답 스키마와 OpenAPI 명세(Contract)의 필수 경로를 검증합니다."""
    health = requests.get(f"{BASE_URL}/api/health", timeout=5)
    assert health.status_code == 200
    body = health.json()
    assert body["status"] == "ok"
    assert isinstance(body["products"], int) and body["products"] >= 5

    spec = requests.get(f"{BASE_URL}/openapi.json", timeout=5)
    assert spec.status_code == 200
    paths = spec.json().get("paths", {})
    for required_path in [
        "/api/health",
        "/api/auth/login",
        "/api/products",
        "/api/orders",
        "/api/orders/me",
        "/api/admin/orders",
    ]:
        assert required_path in paths, f"Missing API contract path: {required_path}"


def test_products_filter_contract():
    """상품 목록 조회 및 카테고리 필터 계약 검증"""
    res = requests.get(f"{BASE_URL}/api/products", params={"category": "Gear"}, timeout=5)
    assert res.status_code == 200
    data = res.json()
    assert data["count"] == len(data["items"])
    assert data["count"] >= 1
    for item in data["items"]:
        assert item["category"] == "Gear"
        for field in ("id", "sku", "name", "price", "stock"):
            assert field in item


def test_auth_missing_and_tampered_token_rejected():
    """인증 헤더 누락 및 위변조된 토큰 요청은 401로 차단되어야 합니다."""
    no_auth = requests.get(f"{BASE_URL}/api/orders/me", timeout=5)
    assert no_auth.status_code == 401

    bad_token = requests.get(
        f"{BASE_URL}/api/orders/me",
        headers={"Authorization": "Bearer invalid.tampered.token"},
        timeout=5,
    )
    assert bad_token.status_code == 401


def test_rbac_user_cannot_access_admin_endpoint():
    """일반 USER 권한으로는 관리자 전용 API(/api/admin/orders) 접근이 차단(403)되어야 합니다."""
    user_auth = _login("qa@qualitygate.io", "qa1234")
    admin_auth = _login("admin@qualitygate.io", "admin1234")

    user_res = requests.get(
        f"{BASE_URL}/api/admin/orders",
        headers={"Authorization": f"Bearer {user_auth['access_token']}"},
        timeout=5,
    )
    assert user_res.status_code == 403

    admin_res = requests.get(
        f"{BASE_URL}/api/admin/orders",
        headers={"Authorization": f"Bearer {admin_auth['access_token']}"},
        timeout=5,
    )
    assert admin_res.status_code == 200
    assert "orders" in admin_res.json()


def test_order_lifecycle_and_boundary_validation():
    """정상 주문 생성 및 수량 경계값(0, 재고 초과) 예외 검증"""
    user_auth = _login("qa@qualitygate.io", "qa1234")
    headers = {"Authorization": f"Bearer {user_auth['access_token']}"}

    # 경계값 1: 수량 0 -> Pydantic validation 422
    zero_qty = requests.post(
        f"{BASE_URL}/api/orders",
        headers=headers,
        json={"product_id": 1, "quantity": 0, "payment_method": "CARD"},
        timeout=5,
    )
    assert zero_qty.status_code == 422

    # 경계값 2: 재고 초과 -> 400
    over_stock = requests.post(
        f"{BASE_URL}/api/orders",
        headers=headers,
        json={"product_id": 3, "quantity": 99, "payment_method": "CARD"},
        timeout=5,
    )
    assert over_stock.status_code == 400

    # 정상 주문 생성 -> 201
    created = requests.post(
        f"{BASE_URL}/api/orders",
        headers=headers,
        json={"product_id": 4, "quantity": 1, "payment_method": "KAKAOPAY"},
        timeout=5,
    )
    assert created.status_code == 201
    order = created.json()
    assert order["order_no"].startswith("ORD-")
    assert order["status"] == "PAID"
