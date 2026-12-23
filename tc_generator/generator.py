#!/usr/bin/env python3
"""Deterministic baseline TC generator driven by YAML specs or CLI presets.

Uses public standards (BVA, EP, Pairwise, RFC email lengths, UTF-8 byte checks)
and generic app/game QA checklists. Contains no proprietary policies or data.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

try:
    import yaml
except ImportError:
    print(
        "[ERROR] PyYAML이 설치되어 있지 않습니다. `pip install pyyaml` 후 다시 실행하세요.",
        file=sys.stderr,
    )
    sys.exit(1)

GITHUB_MD_CHAR_LIMIT = 60_000


@dataclass
class TestCase:
    tc_id: str
    category: str
    subcategory: str
    technique: str
    priority: str
    precondition: str
    steps: str
    test_data: str
    expected_result: str


def csv_safe(value: Any) -> str:
    """Normalize invisible characters and neutralize spreadsheet formula prefixes."""
    text = str(value).replace("\x00", "\\x00").replace("\u200b", "\\u200b")
    if text and text[0] in ("=", "+", "@", "\t", "\r"):
        return "'" + text
    return text


def md_code(value: str, max_display_len: int | None = None) -> str:
    """Render test data safely inside a GitHub Flavored Markdown table cell."""
    raw = str(value)
    orig_len = len(raw)
    safe = (
        raw.replace("\r\n", "\\r\\n")
        .replace("\n", "\\n")
        .replace("\r", "\\r")
        .replace("\x00", "\\x00")
        .replace("\u200b", "\\u200b")
        .replace("|", "\\|")
    )
    if safe == "":
        return "`(빈 문자열)`"
    if safe.strip(" ") == "":
        return f"`{'␣' * len(safe)}` (공백 {len(safe)}칸)"

    lead = len(safe) - len(safe.lstrip(" "))
    trail = len(safe) - len(safe.rstrip(" "))
    note_parts: list[str] = []
    if lead or trail:
        mid_end = len(safe) - trail if trail else len(safe)
        safe = ("␣" * lead) + safe[lead:mid_end] + ("␣" * trail)
        if lead and trail:
            note_parts.append(f"앞 {lead}·뒤 {trail} 공백")
        elif lead:
            note_parts.append(f"앞 공백 {lead}")
        else:
            note_parts.append(f"뒤 공백 {trail}")

    if max_display_len is not None and len(safe) > max_display_len:
        head = max_display_len - 15
        tail = 12
        safe = f"{safe[:head]}…{safe[-tail:]}"
        note_parts.append(f"총 {orig_len}자 · 전체값은 Artifact")

    code = f"`` {safe} ``" if "`" in safe else f"`{safe}`"
    if note_parts:
        return f"{code} ({', '.join(note_parts)})"
    return code


def md_text(value: str) -> str:
    return (
        str(value)
        .replace("\r\n", " ")
        .replace("\n", " ")
        .replace("|", "\\|")
    )


def sanitize_prefix(raw: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "-", raw.strip().lower()).strip("-_")
    return cleaned or "tc-baseline"


def build_domain(target_len: int, label_max: int = 63) -> str:
    """Build a synthetic domain of exact target length respecting per-label max."""
    if target_len == 255 and label_max == 63:
        return f"{'a' * 63}.{'b' * 63}.{'c' * 63}.{'d' * 60}com"
    suffix = ".com"
    rem = target_len - len(suffix)
    if rem < 1:
        return "a.com"
    labels: list[str] = []
    idx = 0
    while rem > 0:
        ch = chr(ord("a") + (idx % 26))
        if rem <= label_max:
            labels.append(ch * rem)
            rem = 0
        elif rem == label_max + 1:
            labels.append(ch * (label_max - 1))
            rem -= label_max
        else:
            labels.append(ch * label_max)
            rem -= label_max + 1
        idx += 1
    return ".".join(labels) + suffix


def build_valid_password(
    length: int,
    require_upper: bool,
    require_lower: bool,
    require_digit: bool,
    require_special: bool,
) -> str:
    parts: list[str] = []
    if require_upper:
        parts.append("A")
    if require_lower:
        parts.append("a")
    if require_digit:
        parts.append("1")
    if require_special:
        parts.append("!")
    base = "".join(parts) or "a"
    if length <= len(base):
        return base[:length]
    return base + "b" * (length - len(base))


def build_utf8_exact(min_len: int, max_len: int, max_bytes: int) -> str:
    """Build a Korean+ASCII string with exact UTF-8 byte length within char bounds."""
    ko_count = max_bytes // 3
    rem = max_bytes % 3
    if min_len <= ko_count + rem <= max_len:
        return "가" * ko_count + "a" * rem
    if max_bytes >= min_len:
        k = min((max_bytes - min_len) // 2, min_len)
        a_cnt = max_bytes - (k * 3)
        if k > 0 and min_len <= k + a_cnt <= max_len:
            return "가" * k + "a" * a_cnt
    return ""


def generate_pairwise_rows(env: dict[str, list[str]]) -> list[dict[str, str]]:
    """Deterministic greedy 2-way covering (Pairwise) generator."""
    keys = [k for k, vals in env.items() if vals]
    if not keys:
        return []
    if len(keys) == 1:
        return [{keys[0]: v} for v in env[keys[0]]]

    uncovered: set[tuple[tuple[str, str], tuple[str, str]]] = set()
    for i in range(len(keys)):
        for j in range(i + 1, len(keys)):
            ki, kj = keys[i], keys[j]
            for vi in env[ki]:
                for vj in env[kj]:
                    uncovered.add(((ki, vi), (kj, vj)))

    key_pos = {k: idx for idx, k in enumerate(keys)}
    rows: list[dict[str, str]] = []
    while uncovered:
        first_pair = sorted(uncovered)[0]
        row: dict[str, str] = {
            first_pair[0][0]: first_pair[0][1],
            first_pair[1][0]: first_pair[1][1],
        }
        for k in keys:
            if k in row:
                continue
            best_val = env[k][0]
            best_gain = -1
            for val in env[k]:
                gain = 0
                for ok, ov in row.items():
                    pair = (
                        ((ok, ov), (k, val))
                        if key_pos[ok] < key_pos[k]
                        else ((k, val), (ok, ov))
                    )
                    if pair in uncovered:
                        gain += 1
                if gain > best_gain:
                    best_gain = gain
                    best_val = val
            row[k] = best_val
        rows.append(row)
        for i in range(len(keys)):
            for j in range(i + 1, len(keys)):
                ki, kj = keys[i], keys[j]
                uncovered.discard(((ki, row[ki]), (kj, row[kj])))
    return rows


class TCBuilder:
    def __init__(self) -> None:
        self.cases: list[TestCase] = []

    def add(
        self,
        category: str,
        subcategory: str,
        technique: str,
        priority: str,
        precondition: str,
        steps: str,
        test_data: str,
        expected_result: str,
    ) -> None:
        tc_id = f"TC-{len(self.cases) + 1:03d}"
        self.cases.append(
            TestCase(
                tc_id=tc_id,
                category=category,
                subcategory=subcategory,
                technique=technique,
                priority=priority,
                precondition=precondition,
                steps=steps,
                test_data=test_data,
                expected_result=expected_result,
            )
        )


def emit_email_cases(b: TCBuilder, field: dict[str, Any]) -> None:
    label = field.get("label", "이메일")
    required = bool(field.get("required", True))
    max_len = int(field.get("max_length", 254))
    local_max = int(field.get("local_part_max", 64))
    label_max = int(field.get("domain_label_max", 63))
    domain = field.get("reserved_domain", "example.com")
    check_rfc_320 = bool(field.get("check_rfc_320", True))
    check_ws = bool(field.get("check_whitespace", True))
    pre = f"{label} 입력 화면 진입"
    step = f"{label} 입력란에 테스트 데이터를 입력 후 제출"

    b.add(label, "정상 형식", "EP", "P0", pre, step, f"user@{domain}", "정상 허용")
    if required:
        b.add(label, "필수값 누락", "EP", "P0", pre, step, "", "필수 입력 안내 노출 및 제출 차단")

    for sub, sample in [
        ("@ 누락", f"user{domain}"),
        ("도메인 누락", "user@"),
        ("로컬 파트 누락", f"@{domain}"),
        ("중복 @", f"a@b@{domain}"),
        ("연속 점(..)", f"user..name@{domain}"),
        ("비ASCII/한글", f"홍길동@{domain}"),
    ]:
        b.add(label, f"형식 오류({sub})", "EP", "P1", pre, step, sample, "이메일 형식 오류 안내 및 제출 차단")

    if check_ws:
        b.add(
            label,
            "앞뒤 공백",
            "Edge",
            "P1",
            pre,
            step,
            f" user@{domain} ",
            "정책에 따라 자동 Trim 후 허용 또는 형식 오류로 차단 (500 미발생)",
        )

    b.add(label, f"로컬 파트 최대({local_max}자)", "BVA", "P1", pre, step, f"{'a' * local_max}@{domain}", "정상 허용 또는 정책에 따른 길이 안내")
    b.add(label, f"로컬 파트 초과({local_max + 1}자)", "BVA", "P1", pre, step, f"{'a' * (local_max + 1)}@{domain}", "형식/길이 오류 안내 및 제출 차단")

    rfc_syms = "!#$%&'*+-/=?^_`{|}~"
    local_sym = f"user.{rfc_syms}" + "a" * max(0, local_max - len(f"user.{rfc_syms}"))
    b.add(
        label,
        f"로컬 파트 RFC 특수문자({len(local_sym)}자)",
        "Edge",
        "P2",
        pre,
        step,
        f"{local_sym}@{domain}",
        "서비스 허용 정책에 따라 일관되게 허용/차단 (파싱 오류·500 미발생)",
    )

    b.add(label, f"도메인 라벨 최대({label_max}자)", "BVA", "P2", pre, step, f"user@{'a' * label_max}.com", "정상 허용 또는 길이 정책 안내")
    b.add(label, f"도메인 라벨 초과({label_max + 1}자)", "BVA", "P1", pre, step, f"user@{'a' * (label_max + 1)}.com", "형식 오류 안내 및 제출 차단")

    d_exact = build_domain(max_len - local_max - 1, label_max)
    e_exact = f"{'a' * local_max}@{d_exact}"
    b.add(label, f"전체 길이 최대({len(e_exact)}자)", "BVA", "P1", pre, step, e_exact, "정상 허용 또는 안내 메시지 노출 (절단·500 미발생)")

    d_over = build_domain(max_len - local_max, label_max)
    e_over = f"{'a' * local_max}@{d_over}"
    b.add(label, f"전체 길이 초과({len(e_over)}자)", "BVA", "P1", pre, step, e_over, "최대 길이 초과 안내 노출 및 제출 차단")

    if check_rfc_320 and max_len < 320:
        d_320 = build_domain(255, 63)
        e_320 = f"{'a' * 64}@{d_320}"
        b.add(
            label,
            f"RFC 5322 경계({len(e_320)}자)",
            "Edge",
            "P2",
            pre,
            step,
            e_320,
            f"서비스 기준({max_len}자) 초과 시 차단 및 예외/500 미발생",
        )


def emit_password_cases(b: TCBuilder, field: dict[str, Any]) -> None:
    label = field.get("label", "비밀번호")
    required = bool(field.get("required", True))
    min_len = int(field.get("min_length", 8))
    max_len = int(field.get("max_length", 64))
    req_u = bool(field.get("require_upper", True))
    req_l = bool(field.get("require_lower", True))
    req_d = bool(field.get("require_digit", True))
    req_s = bool(field.get("require_special", True))
    allow_ws = bool(field.get("allow_whitespace", False))
    pre = f"{label} 입력 화면 진입"
    step = f"{label} 입력란에 테스트 데이터를 입력 후 제출"

    valid_min = build_valid_password(min_len, req_u, req_l, req_d, req_s)
    valid_max = build_valid_password(max_len, req_u, req_l, req_d, req_s)

    b.add(label, f"최소 길이({min_len}자, 조합 충족)", "BVA", "P0", pre, step, valid_min, "정상 허용")
    b.add(label, f"최대 길이({max_len}자, 조합 충족)", "BVA", "P1", pre, step, valid_max, "정상 허용")
    if required:
        b.add(label, "필수값 누락", "EP", "P0", pre, step, "", "필수 입력 안내 노출 및 제출 차단")
    if min_len >= 2:
        b.add(
            label,
            f"최소 미만({min_len - 1}자)",
            "BVA",
            "P0",
            pre,
            step,
            build_valid_password(min_len - 1, req_u, req_l, req_d, req_s),
            "최소 길이 안내 노출 및 제출 차단",
        )
    b.add(
        label,
        f"최대 초과({max_len + 1}자)",
        "BVA",
        "P1",
        pre,
        step,
        build_valid_password(max_len + 1, req_u, req_l, req_d, req_s),
        "최대 길이 초과 안내 노출 또는 입력 제한",
    )

    if req_u:
        b.add(label, "대문자 누락", "EP", "P1", pre, step, valid_min.lower(), "비밀번호 조합 규칙 안내 및 차단")
    if req_l:
        b.add(label, "소문자 누락", "EP", "P1", pre, step, valid_min.upper(), "비밀번호 조합 규칙 안내 및 차단")
    if req_d:
        no_digit = re.sub(r"\d", "z", valid_min)
        b.add(label, "숫자 누락", "EP", "P1", pre, step, no_digit, "비밀번호 조합 규칙 안내 및 차단")
    if req_s:
        no_spec = re.sub(r"[^a-zA-Z0-9]", "z", valid_min)
        b.add(label, "특수문자 누락", "EP", "P1", pre, step, no_spec, "비밀번호 조합 규칙 안내 및 차단")
    if not allow_ws:
        ws_val = valid_min[:-1] + " " if len(valid_min) >= 2 else " "
        b.add(label, "공백 포함", "Edge", "P1", pre, step, ws_val, "공백 허용 불가 안내 노출 및 차단")


def emit_text_cases(b: TCBuilder, field: dict[str, Any]) -> None:
    label = field.get("label", "텍스트")
    required = bool(field.get("required", True))
    min_len = int(field.get("min_length", 2))
    max_len = int(field.get("max_length", 12))
    max_bytes = field.get("max_utf8_bytes")
    allow_ws = bool(field.get("allow_whitespace", False))
    allow_emoji = bool(field.get("allow_emoji", False))
    allow_spec = bool(field.get("allow_special_chars", False))
    forbidden_words = [str(w) for w in (field.get("forbidden_words") or [])]

    pre = f"{label} 입력 화면 진입"
    step = f"{label} 입력란에 테스트 데이터를 입력 후 저장/제출"

    valid_min = "가" * min_len if max_bytes is None or min_len * 3 <= int(max_bytes) else "a" * min_len
    valid_max = "a" * max_len

    if required:
        b.add(label, "필수값 누락", "EP", "P0", pre, step, "", "필수 입력 안내 노출 및 차단")
    b.add(label, "공백만 입력", "Edge", "P0", pre, step, "   ", "유효하지 않은 입력 안내 및 차단")
    if min_len >= 2:
        b.add(label, f"최소 미만({min_len - 1}자)", "BVA", "P0", pre, step, "a" * (min_len - 1), "최소 글자 수 안내 노출 및 차단")
    b.add(label, f"최소 경계({min_len}자)", "BVA", "P0", pre, step, valid_min, "정상 저장")
    b.add(label, f"최대 경계({max_len}자)", "BVA", "P0", pre, step, valid_max, "정상 저장")
    b.add(label, f"최대 초과({max_len + 1}자)", "BVA", "P0", pre, step, "a" * (max_len + 1), "최대 글자 수 안내 노출 또는 입력 제한")

    if max_bytes is not None:
        mb = int(max_bytes)
        exact_u = build_utf8_exact(min_len, max_len, mb)
        if exact_u:
            b.add(
                label,
                f"UTF-8 바이트 최대({len(exact_u)}자/{len(exact_u.encode('utf-8'))}B)",
                "BVA",
                "P1",
                pre,
                step,
                exact_u,
                "바이트 한도 내 정상 저장 (문자 깨짐/절단 없음)",
            )
        over_k = (mb // 3) + 1
        over_u = "가" * over_k + "a" * max(0, min_len - over_k)
        if len(over_u) <= max_len and len(over_u.encode("utf-8")) > mb:
            b.add(
                label,
                f"UTF-8 바이트 초과({len(over_u)}자/{len(over_u.encode('utf-8'))}B)",
                "Edge",
                "P1",
                pre,
                step,
                over_u,
                f"글자 수({max_len}자) 이하라도 {mb}B 초과 시 차단 또는 정책 안내",
            )

    if len(valid_min) >= 2:
        ws_mid = valid_min[0] + " " + valid_min[1:]
    else:
        ws_mid = "a b"
    b.add(
        label,
        "앞뒤 공백",
        "Edge",
        "P1",
        pre,
        step,
        f" {valid_min} ",
        "자동 Trim 후 저장 또는 공백 불가 안내" if not allow_ws else "정책에 따라 허용/정규화",
    )
    b.add(
        label,
        "중간 공백",
        "EP",
        "P1",
        pre,
        step,
        ws_mid,
        "정상 허용" if allow_ws else "공백 포함 불가 안내 및 차단",
    )
    b.add(
        label,
        "이모지 포함",
        "Edge",
        "P1",
        pre,
        step,
        "가😀나",
        "정상 저장 및 깨짐 없음" if allow_emoji else "허용되지 않은 문자 안내 및 차단 (500 미발생)",
    )
    b.add(
        label,
        "Zero-width 공백(U+200B)",
        "Edge",
        "P1",
        pre,
        step,
        "가\u200b나",
        "비노출 문자 제거 또는 차단 (중복/금칙어 우회 방지)",
    )
    b.add(
        label,
        "특수문자 포함",
        "EP",
        "P1",
        pre,
        step,
        "가!@나",
        "정상 허용" if allow_spec else "특수문자 불가 안내 및 차단",
    )

    for word in forbidden_words:
        b.add(label, f"금칙어({word})", "EP", "P1", pre, step, word, "금칙어/예약어 사용 불가 안내 및 차단")
        if word.islower() and word.isascii():
            b.add(label, f"금칙어 대문자 우회({word.upper()})", "Edge", "P2", pre, step, word.upper(), "대소문자 무관 차단")


def emit_integer_cases(b: TCBuilder, field: dict[str, Any]) -> None:
    label = field.get("label", "수량")
    required = bool(field.get("required", True))
    min_v = int(field.get("min_value", 1))
    max_v = int(field.get("max_value", 99))
    allow_zero = bool(field.get("allow_zero", False))
    allow_neg = bool(field.get("allow_negative", False))
    pre = f"{label} 입력/선택 화면 진입"
    step = f"{label} 값 입력 후 요청 실행"

    b.add(label, f"최소 경계({min_v})", "BVA", "P0", pre, step, str(min_v), "정상 처리")
    if min_v + 1 < max_v:
        b.add(label, f"최소+1({min_v + 1})", "BVA", "P2", pre, step, str(min_v + 1), "정상 처리")
    b.add(label, f"최대 경계({max_v})", "BVA", "P0", pre, step, str(max_v), "정상 처리")
    b.add(label, f"최대 초과({max_v + 1})", "BVA", "P0", pre, step, str(max_v + 1), "최대값 초과 안내 및 차단")

    if not allow_zero and min_v > 0:
        b.add(label, "0 입력", "BVA", "P0", pre, step, "0", "허용 범위 오류 안내 및 차단")
    elif min_v > 0:
        b.add(label, f"최소 미만({min_v - 1})", "BVA", "P0", pre, step, str(min_v - 1), "최소값 미만 안내 및 차단")

    if not allow_neg:
        b.add(label, "음수 입력", "EP", "P0", pre, step, "-1", "음수 입력 차단 (비정상 차감/증가 방지)")
    if required:
        b.add(label, "필수값 누락", "EP", "P1", pre, step, "", "필수 입력 안내 및 차단")

    b.add(label, "실수/소수 입력", "EP", "P1", pre, step, "1.5", "정수만 허용 안내 및 차단")
    b.add(label, "문자열 타입 주입", "EP", "P1", pre, step, "abc", "숫자 형식 오류 안내 및 차단")
    b.add(label, "초대형 정수(오버플로)", "Edge", "P1", pre, step, "99999999999999999999999", "범위 초과 차단 (서버 500·오버플로 미발생)")


def emit_login_preset(b: TCBuilder, policy: dict[str, Any]) -> None:
    cat = "인증/로그인 기본"
    max_fail = int(policy.get("max_failed_attempts", 5))
    lock_min = int(policy.get("lockout_minutes", 15))
    sess_min = int(policy.get("session_timeout_minutes", 30))
    allow_dup = bool(policy.get("allow_duplicate_login", False))
    reset_min = policy.get("password_reset_token_minutes")

    b.add(cat, "정상 로그인", "ST", "P0", "가입된 활성 계정", "유효한 자격증명 입력 후 로그인", "등록 계정 + 정상 비밀번호", "인증 성공 및 메인 화면 진입")
    b.add(cat, "비밀번호 불일치", "EP", "P0", "가입된 활성 계정", "잘못된 비밀번호로 로그인 시도", "등록 계정 + 오입력 비밀번호", "인증 실패 안내 노출 및 계정 상태 정보 과노출 없음")
    b.add(cat, "미가입 계정 로그인", "EP", "P0", "비로그인 상태", "존재하지 않는 계정으로 로그인 시도", "unregistered@example.com", "동일 수준의 인증 실패 안내 노출")
    b.add(cat, "정지/탈퇴 계정 로그인", "ST", "P0", "정지 또는 탈퇴 상태 계정", "로그인 시도", "상태=suspended/withdrawn", "로그인 차단 및 정책 안내 노출")
    b.add(cat, f"연속 실패 {max_fail - 1}회(잠금 직전)", "BVA", "P1", "활성 계정, 실패 카운트 0", f"오입력 비밀번호 {max_fail - 1}회 반복", f"fail_count={max_fail - 1}", "잠금 미적용(정상 비밀번호 입력 시 로그인 가능)")
    b.add(cat, f"연속 실패 {max_fail}회(계정 잠금)", "BVA", "P0", "활성 계정, 실패 카운트 0", f"오입력 비밀번호 {max_fail}회 반복", f"fail_count={max_fail}", f"계정 잠금({lock_min}분) 및 이후 정상 비밀번호 로그인 차단")
    b.add(cat, f"세션 만료({sess_min}분 경과)", "ST", "P1", "로그인 완료 상태", f"{sess_min}분 유휴 후 보호 API/화면 요청", f"idle={sess_min}m+", "인증 만료 처리 및 로그인 화면 유도")
    b.add(
        cat,
        "중복 로그인 처리",
        "ST",
        "P1",
        "기기 A에서 로그인 상태",
        "기기 B에서 동일 계정으로 로그인 시도",
        "session_A + session_B",
        "동시 세션 허용" if allow_dup else "기존 세션 만료 또는 신규 로그인 차단 정책 일치",
    )
    if reset_min is not None:
        b.add(
            cat,
            f"비밀번호 재설정 토큰 만료({int(reset_min)}분)",
            "BVA",
            "P1",
            "재설정 토큰 발급됨",
            f"발급 {int(reset_min)}분 초과 후 링크 접속",
            f"elapsed={int(reset_min) + 1}m",
            "만료 안내 노출 및 재발급 유도",
        )
    b.add(cat, "로그인 버튼 연속 탭(따닥)", "Edge", "P1", "유효 자격증명 입력 완료", "로그인 버튼 빠르게 2회 이상 클릭", "double-submit", "단일 인증 요청만 처리 (중복 세션·오류 팝업 미발생)")
    b.add(cat, "로그아웃 후 뒤로가기", "ST", "P1", "로그인 → 로그아웃 완료", "브라우저/앱 뒤로가기 및 이전 API 재호출", "expired_session", "인증 필요 화면으로 차단 (민감 데이터 캐시 미노출)")


def emit_game_login_preset(b: TCBuilder, policy: dict[str, Any], game_checks: dict[str, Any]) -> None:
    cat = "게임 접속/세션"
    max_fail = int(policy.get("max_failed_attempts", 5))
    lock_min = int(policy.get("lockout_minutes", 10))
    sess_min = int(policy.get("session_timeout_minutes", 60))
    allow_dup = bool(policy.get("allow_duplicate_login", False))
    maint = bool(policy.get("maintenance_mode_supported", False) or game_checks.get("maintenance_entry_block", False))

    b.add(cat, "정상 접속 및 로비 진입", "ST", "P0", "정상 서비스 상태, 활성 계정", "로그인 후 로비 화면까지 진입", "valid_account", "계정 데이터·재화 정상 로드")
    b.add(cat, "인증 실패", "EP", "P0", "비로그인 상태", "잘못된 자격증명으로 접속", "invalid_credential", "실패 안내 노출 및 재시도 가능")
    b.add(cat, f"실패 {max_fail}회 잠금", "BVA", "P1", "활성 계정", f"인증 실패 {max_fail}회 반복", f"fail_count={max_fail}", f"임시 차단({lock_min}분) 적용")
    b.add(cat, "중복 접속 처리", "ST", "P0", "단말 A 접속 중", "단말 B에서 동일 계정 접속", "device_A + device_B", "동시 접속 허용" if allow_dup else "기존 단말 강제 종료 안내 또는 신규 접속 차단")
    b.add(cat, f"장기 유휴/세션 만료({sess_min}분)", "ST", "P1", "로비 대기 상태", f"{sess_min}분 경과 후 서버 요청", f"idle={sess_min}m+", "세션 만료 안내 및 재로그인 유도")
    if maint:
        b.add(cat, "점검 중 진입 차단", "ST", "P0", "서버 점검 모드 활성화", "클라이언트 접속 시도", "maintenance=true", "점검 공지 팝업 노출 및 게임 진입 차단")
    b.add(cat, "백그라운드 전환 후 복귀", "Edge", "P1", "로비 진입 상태", "앱 백그라운드 전환 후 복귀", "bg_fg_cycle", "화면 깨짐·중복 팝업 없이 상태 유지 또는 정상 재접속")


def emit_game_reward_preset(b: TCBuilder, game_checks: dict[str, Any]) -> None:
    cat = "게임 보상/인벤토리"
    if game_checks.get("double_tap_guard", True):
        b.add(cat, "보상 수령 버튼 중복 탭(따닥)", "Edge", "P0", "수령 가능 보상 1건 존재", "수령 버튼 빠르게 2회 이상 연타", "concurrent_claim_req=2", "1회만 지급되고 중복 지급·오류 코드 미발생")
    if game_checks.get("reconnect_state_sync", True):
        b.add(cat, "수령 직후 네트워크 단절/재접속", "ST", "P0", "수령 가능 보상 1건 존재", "요청 중 네트워크 끊김 → 재접속", "disconnect_during_claim", "서버-클라이언트 재화/인벤토리 상태 일치 (유실·복제 없음)")
    if game_checks.get("insufficient_inventory_guard", True):
        b.add(cat, "인벤토리 가득 참 상태에서 수령", "ST", "P0", "인벤토리 여유 슬롯 0", "아이템 보상 수령 시도", "free_slots=0", "수령 차단 안내 또는 우편함 이동 등 정책 일치")
    if game_checks.get("insufficient_currency_guard", True):
        b.add(cat, "재화 부족 상태에서 교환/구매", "EP", "P0", "보유 재화 < 필요 재화", "교환/구매 요청", "balance = cost - 1", "재화 부족 안내 및 잔액 마이너스 방지")
    if game_checks.get("expired_event_block", True):
        b.add(cat, "만료된 이벤트/쿠폰 수령", "BVA", "P1", "종료 시각 경과 상태", "보상 수령 또는 쿠폰 입력", "now = expire_at + 1s", "기간 만료 안내 노출 및 지급 차단")


def emit_security_basic_preset(b: TCBuilder) -> None:
    cat = "공통 입력 보안"
    pre = "텍스트 입력 가능한 모든 필드"
    step = "보안 점검 문자열 입력 후 저장/재조회"
    probes = [
        ("XSS 스크립트 반사 점검", "<script>alert(1)</script>", "스크립트 미실행 및 이스케이프/차단 처리"),
        ("SQL 인젝션 문자열 점검", "' OR '1'='1", "인증 우회·비정상 조회·SQL 오류 노출 미발생"),
        ("경로 순회 문자열 점검", "../etc/passwd", "단순 문자열 처리 또는 차단 (파일 노출 없음)"),
        ("널 바이트/제어문자 점검", "test\x00value", "서버 500·파싱 예외 없이 정상 차단 또는 정제"),
        ("CSV/엑셀 수식 주입 점검", "=1+1", "CSV 내보내기 시 수식 실행되지 않도록 이스케이프 처리"),
    ]
    for sub, payload, expected in probes:
        b.add(cat, sub, "SEC", "P1", pre, step, payload, expected)


def emit_pairwise_cases(b: TCBuilder, pairwise_env: dict[str, list[str]]) -> None:
    rows = generate_pairwise_rows(pairwise_env)
    for row in rows:
        combo = " / ".join(f"{k}={v}" for k, v in row.items())
        b.add(
            "환경 조합(Pairwise)",
            "핵심 시나리오 호환성",
            "PW",
            "P2",
            combo,
            "해당 환경에서 P0 핵심 흐름(진입·입력·제출) 1회 수행",
            combo,
            "레이아웃 깨짐·입력 차단·크래시 없이 정상 동작",
        )


def generate_from_spec(spec: dict[str, Any]) -> list[TestCase]:
    b = TCBuilder()
    policy = spec.get("auth_policy") or {}
    game_checks = spec.get("game_checks") or {}
    presets = [str(p) for p in (spec.get("presets") or [])]

    for field in spec.get("fields") or []:
        ftype = str(field.get("type", "text")).lower()
        if ftype == "email":
            emit_email_cases(b, field)
        elif ftype == "password":
            emit_password_cases(b, field)
        elif ftype == "integer":
            emit_integer_cases(b, field)
        else:
            emit_text_cases(b, field)

    for preset in presets:
        if preset == "login":
            emit_login_preset(b, policy)
        elif preset == "game_login":
            emit_game_login_preset(b, policy, game_checks)
        elif preset == "game_reward":
            emit_game_reward_preset(b, game_checks)
        elif preset == "security_basic":
            emit_security_basic_preset(b)

    pairwise_env = spec.get("pairwise_env") or {}
    if pairwise_env:
        emit_pairwise_cases(b, pairwise_env)

    return b.cases


def build_summary_counts(cases: list[TestCase]) -> dict[str, dict[str, int]]:
    return {
        "by_category": dict(Counter(c.category for c in cases)),
        "by_technique": dict(Counter(c.technique for c in cases)),
        "by_priority": dict(Counter(c.priority for c in cases)),
    }


def render_markdown(meta: dict[str, Any], cases: list[TestCase], truncate_for_github: bool = False) -> str:
    counts = build_summary_counts(cases)
    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    tech_line = " · ".join(f"{k} `{v}`" for k, v in counts["by_technique"].items())
    prio_line = " · ".join(f"{k} `{v}`" for k, v in sorted(counts["by_priority"].items()))

    lines = [
        f"## TC 밑바탕 자동 생성 결과 — {md_text(meta.get('title', 'Baseline TC'))}",
        "",
        f"- **Spec ID:** `{meta.get('spec_id', 'CUSTOM')}` | **Domain:** `{meta.get('domain', 'custom')}` | **총 건수:** **`{len(cases)}건`**",
        f"- **생성 시각:** `{now_str}` (결정론적 규칙 엔진, 외부 LLM 호출 없음)",
        f"- **기법별 분포:** {tech_line}",
        f"- **우선순위별 분포:** {prio_line}",
        "- **표기 안내:** `␣`는 공백 시각화(CSV/JSON 원본에는 실제 공백 저장) · `\\u200b`는 Zero-width 공백 · `\\x00`은 널 바이트",
        "",
        "",
        "| TC_ID | 분류 | 세부 항목 | 기법 | 우선순위 | 사전조건 | 테스트 데이터(복붙용) | 기대결과 |",
        "| :--- | :--- | :--- | :---: | :---: | :--- | :--- | :--- |",
    ]

    truncated = False
    max_disp = 48 if truncate_for_github else None
    for c in cases:
        row = (
            f"| `{c.tc_id}` | {md_text(c.category)} | {md_text(c.subcategory)} "
            f"| `{c.technique}` | `{c.priority}` | {md_text(c.precondition)} "
            f"| {md_code(c.test_data, max_display_len=max_disp)} | {md_text(c.expected_result)} |"
        )
        if truncate_for_github and sum(len(x) + 1 for x in lines) + len(row) > GITHUB_MD_CHAR_LIMIT:
            truncated = True
            break
        lines.append(row)

    if truncated:
        lines.append("")
        lines.append("> **안내:** GitHub 요약/댓글 길이 제한으로 일부 행이 생략되었습니다. 전체 TC는 Artifact의 CSV/Markdown 파일에서 확인하세요.")

    return "\n".join(lines) + "\n"


def default_preset_spec(preset: str) -> dict[str, Any]:
    repo_root = Path(__file__).resolve().parent.parent
    candidate_map = {
        "app_login": repo_root / "specs" / "sample_app_login.yaml",
        "game_basic": repo_root / "specs" / "sample_game_feature.yaml",
    }
    path = candidate_map.get(preset)
    if path and path.exists():
        return yaml.safe_load(path.read_text(encoding="utf-8"))
    if preset == "game_basic":
        return {
            "meta": {"spec_id": "GAME-BASIC-CLI", "title": "게임 기본 점검 (CLI 프리셋)", "domain": "game_basic"},
            "presets": ["game_login", "game_reward", "security_basic"],
            "auth_policy": {"max_failed_attempts": 5, "lockout_minutes": 10, "session_timeout_minutes": 60},
            "fields": [
                {"name": "player_nickname", "label": "캐릭터 닉네임", "type": "text", "required": True, "min_length": 2, "max_length": 10, "max_utf8_bytes": 20, "forbidden_words": ["gm", "system"]},
                {"name": "item_claim_qty", "label": "아이템 수령 수량", "type": "integer", "required": True, "min_value": 1, "max_value": 999},
            ],
            "game_checks": {"double_tap_guard": True, "reconnect_state_sync": True, "insufficient_inventory_guard": True, "insufficient_currency_guard": True, "maintenance_entry_block": True, "expired_event_block": True},
            "pairwise_env": {"platform": ["Android", "iOS", "PC"], "network": ["Wi-Fi", "Cellular", "Disconnect-Reconnect"]},
        }
    return {
        "meta": {"spec_id": "APP-AUTH-CLI", "title": "웹/앱 로그인 기본 점검 (CLI 프리셋)", "domain": "app_login"},
        "presets": ["login", "security_basic"],
        "auth_policy": {"max_failed_attempts": 5, "lockout_minutes": 15, "session_timeout_minutes": 30},
        "fields": [
            {"name": "email", "label": "이메일", "type": "email", "required": True, "max_length": 254, "local_part_max": 64, "domain_label_max": 63, "check_rfc_320": True, "check_whitespace": True, "reserved_domain": "example.com"},
            {"name": "password", "label": "비밀번호", "type": "password", "required": True, "min_length": 8, "max_length": 64},
            {"name": "nickname", "label": "표시 닉네임", "type": "text", "required": True, "min_length": 2, "max_length": 12, "max_utf8_bytes": 24, "forbidden_words": ["admin", "operator"]},
            {"name": "order_quantity", "label": "주문 수량", "type": "integer", "required": True, "min_value": 1, "max_value": 99},
        ],
        "pairwise_env": {"platform": ["Web-Desktop", "Web-Mobile", "App"], "network": ["Normal", "Slow-3G", "Offline-Recover"]},
    }


def apply_overrides(spec: dict[str, Any], args: argparse.Namespace) -> dict[str, Any]:
    meta = spec.setdefault("meta", {})
    if args.title:
        meta["title"] = args.title
    if args.max_failed_attempts is not None:
        spec.setdefault("auth_policy", {})["max_failed_attempts"] = args.max_failed_attempts

    fields = spec.get("fields") or []
    for f in fields:
        if f.get("type", "text").lower() == "text":
            if args.text_label:
                f["label"] = args.text_label
            if args.min_len is not None:
                f["min_length"] = args.min_len
            if args.max_len is not None:
                f["max_length"] = args.max_len
            if args.max_utf8_bytes is not None:
                f["max_utf8_bytes"] = args.max_utf8_bytes
            if args.allow_whitespace is not None:
                f["allow_whitespace"] = args.allow_whitespace == "true"
            if args.allow_emoji is not None:
                f["allow_emoji"] = args.allow_emoji == "true"
            break

    if args.max_qty is not None:
        for f in fields:
            if f.get("type", "").lower() == "integer":
                f["max_value"] = args.max_qty
                break

    if args.include_security == "false":
        spec["presets"] = [p for p in (spec.get("presets") or []) if p != "security_basic"]

    return spec


def write_outputs(
    spec: dict[str, Any],
    cases: list[TestCase],
    output_dir: Path,
    prefix: str,
    summary_path: Path | None,
) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    meta = spec.get("meta") or {}

    csv_path = output_dir / f"{prefix}.csv"
    fieldnames = [
        "tc_id",
        "category",
        "subcategory",
        "technique",
        "priority",
        "precondition",
        "steps",
        "test_data",
        "expected_result",
    ]
    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for c in cases:
            writer.writerow({k: csv_safe(v) for k, v in asdict(c).items()})

    md_path = output_dir / f"{prefix}.md"
    md_path.write_text(render_markdown(meta, cases, truncate_for_github=False), encoding="utf-8")

    json_path = output_dir / f"{prefix}.json"
    payload = {
        "meta": meta,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "total_cases": len(cases),
        "summary": build_summary_counts(cases),
        "cases": [asdict(c) for c in cases],
    }
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    if summary_path is not None:
        summary_path.parent.mkdir(parents=True, exist_ok=True)
        summary_path.write_text(render_markdown(meta, cases, truncate_for_github=True), encoding="utf-8")

    print(f"[OK] Generated {len(cases)} test cases:")
    print(f"  - CSV : {csv_path}")
    print(f"  - MD  : {md_path}")
    print(f"  - JSON: {json_path}")
    if summary_path is not None:
        print(f"  - SUM : {summary_path}")


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Deterministic baseline TC generator")
    p.add_argument("--spec", help="Path to YAML spec file")
    p.add_argument("--preset", choices=["app_login", "game_basic"], default="app_login", help="Fallback preset when --spec is omitted")
    p.add_argument("--output-dir", default="tc_output", help="Output directory for CSV/MD/JSON")
    p.add_argument("--prefix", help="Output filename prefix (default: meta.spec_id)")
    p.add_argument("--github-summary", help="Optional path to write GitHub-safe Markdown summary")
    # Optional quick overrides (used by workflow_dispatch / IssueOps)
    p.add_argument("--title", help="Override spec title")
    p.add_argument("--text-label", help="Override first text field label")
    p.add_argument("--min-len", type=int, help="Override first text field min_length")
    p.add_argument("--max-len", type=int, help="Override first text field max_length")
    p.add_argument("--max-utf8-bytes", type=int, help="Override first text field max_utf8_bytes")
    p.add_argument("--max-qty", type=int, help="Override first integer field max_value")
    p.add_argument("--max-failed-attempts", type=int, help="Override auth_policy.max_failed_attempts")
    p.add_argument("--allow-whitespace", choices=["true", "false"], help="Override first text field allow_whitespace")
    p.add_argument("--allow-emoji", choices=["true", "false"], help="Override first text field allow_emoji")
    p.add_argument("--include-security", choices=["true", "false"], default="true", help="Include security_basic preset")
    return p.parse_args()


def main() -> None:
    args = parse_args()
    if args.spec:
        spec_path = Path(args.spec)
        if not spec_path.exists():
            print(f"[ERROR] Spec file not found: {spec_path}", file=sys.stderr)
            sys.exit(1)
        spec = yaml.safe_load(spec_path.read_text(encoding="utf-8"))
        if not isinstance(spec, dict):
            print("[ERROR] Spec YAML must be a mapping object.", file=sys.stderr)
            sys.exit(1)
    else:
        spec = default_preset_spec(args.preset)

    spec = apply_overrides(spec, args)
    cases = generate_from_spec(spec)
    raw_prefix = args.prefix or str((spec.get("meta") or {}).get("spec_id") or args.preset)
    prefix = sanitize_prefix(raw_prefix)
    summary_path = Path(args.github_summary) if args.github_summary else None
    write_outputs(spec, cases, Path(args.output_dir), prefix, summary_path)


if __name__ == "__main__":
    main()
