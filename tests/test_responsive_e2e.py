import os
import pytest
from playwright.sync_api import Page, expect

BASE_URL = os.getenv("BASE_URL", "http://127.0.0.1:8000")

VIEWPORTS = [
    ("desktop", 1920, 1080),
    ("tablet", 768, 1024),
    ("mobile", 390, 844),
]


@pytest.mark.parametrize("viewport_name,width,height", VIEWPORTS)
def test_responsive_layout_no_horizontal_overflow(page: Page, viewport_name: str, width: int, height: int):
    """Desktop / Tablet / Mobile 뷰포트에서 가로 스크롤 깨짐(오버플로우)이 없는지 검증합니다."""
    page.set_viewport_size({"width": width, "height": height})
    page.goto(BASE_URL, wait_until="networkidle")

    expect(page.get_by_test_id("product-grid")).to_be_visible()
    has_overflow = page.evaluate(
        "() => document.documentElement.scrollWidth > window.innerWidth"
    )
    assert not has_overflow, f"Horizontal overflow detected on {viewport_name} ({width}x{height})"


def test_end_to_end_login_filter_and_order(page: Page):
    """카테고리 필터 -> 로그인 -> 상품 선택 -> 주문 완료까지 핵심 E2E 여정을 검증합니다."""
    page.set_viewport_size({"width": 1280, "height": 800})
    page.goto(BASE_URL, wait_until="networkidle")

    # 1. 카테고리 필터링 (Display)
    page.get_by_test_id("category-filter").select_option("Display")
    expect(page.get_by_test_id("product-card-3")).to_be_visible()

    # 2. 로그인
    page.get_by_test_id("login-email").fill("qa@qualitygate.io")
    page.get_by_test_id("login-password").fill("qa1234")
    page.get_by_test_id("login-btn").click()

    expect(page.get_by_test_id("auth-status")).to_contain_text("USER")
    expect(page.get_by_test_id("status-banner")).to_contain_text("로그인 성공")

    # 3. 상품 선택 및 주문
    page.get_by_test_id("select-product-3").click()
    expect(page.get_by_test_id("selected-product-label")).to_contain_text("Monitor")
    expect(page.get_by_test_id("order-btn")).to_be_enabled()

    page.get_by_test_id("order-qty").fill("1")
    page.get_by_test_id("order-btn").click()

    banner = page.get_by_test_id("status-banner")
    expect(banner).to_be_visible()
    expect(banner).to_contain_text("주문 완료! 주문번호: ORD-")
