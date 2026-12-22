import os
from pathlib import Path

from PIL import Image, ImageChops
from playwright.sync_api import Page

BASE_URL = os.getenv("BASE_URL", "http://127.0.0.1:8000")
VISUAL_DIR = Path("artifacts/visual")
BASELINE_DIR = Path("tests/visual_baselines")
DIFF_THRESHOLD_PERCENT = 1.0


def _compare_images(baseline_path: Path, current_path: Path, diff_path: Path) -> float:
    """두 이미지의 픽셀 차이를 계산하고, 달라진 영역을 빨간색으로 표시한 Diff 이미지를 저장합니다."""
    base_img = Image.open(baseline_path).convert("RGB")
    curr_img = Image.open(current_path).convert("RGB")

    if base_img.size != curr_img.size:
        curr_img = curr_img.resize(base_img.size)

    diff = ImageChops.difference(base_img, curr_img)
    diff_pixels = diff.getdata()
    total_pixels = len(diff_pixels)
    changed_count = 0

    highlight = curr_img.copy()
    highlight_data = []
    curr_data = curr_img.getdata()

    for d, c in zip(diff_pixels, curr_data):
        if d[0] > 15 or d[1] > 15 or d[2] > 15:
            changed_count += 1
            highlight_data.append((255, 0, 0))
        else:
            highlight_data.append(c)

    highlight.putdata(highlight_data)
    diff_path.parent.mkdir(parents=True, exist_ok=True)
    highlight.save(diff_path)

    return round((changed_count / total_pixels) * 100, 3) if total_pixels > 0 else 0.0


def test_visual_regression_light_and_dark_mode(page: Page):
    """라이트모드/다크모드 화면을 기준 이미지와 픽셀 단위로 비교합니다."""
    VISUAL_DIR.mkdir(parents=True, exist_ok=True)
    BASELINE_DIR.mkdir(parents=True, exist_ok=True)

    page.set_viewport_size({"width": 1280, "height": 800})
    page.goto(BASE_URL, wait_until="networkidle")

    for mode in ("light", "dark"):
        if mode == "dark":
            page.get_by_test_id("theme-toggle").click()
            page.wait_for_timeout(200)

        current_path = VISUAL_DIR / f"home_{mode}_current.png"
        baseline_path = BASELINE_DIR / f"home_{mode}_baseline.png"
        diff_path = VISUAL_DIR / f"home_{mode}_diff.png"

        page.screenshot(path=str(current_path), full_page=True)

        if not baseline_path.exists():
            page.screenshot(path=str(baseline_path), full_page=True)
            continue

        diff_percent = _compare_images(baseline_path, current_path, diff_path)
        assert diff_percent <= DIFF_THRESHOLD_PERCENT, (
            f"Visual regression detected in {mode} mode: "
            f"{diff_percent}% pixels changed (threshold: {DIFF_THRESHOLD_PERCENT}%)"
        )
