"""직업 상태 1차 필드·분야 개편 검증(docs/11 3-0·3-1, 2026-11-30).

배경: 사건 종류 분기(프로필 게이트)는 '직업 상태'로 동작하는데 종전에는 상태를 분야·고용형태에서
간접 파생했다 — 분야만 고른 입력은 분기 미적용, 주부·은퇴는 구직자로 처리, 은퇴 규칙은 도달 불가.
상태를 직접 받고(8종), 종전 저장분은 종전 규칙 그대로 읽는다. 반례(종전 동작 불변·주부 중립)를
함께 둔다.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import get_args

import pytest
from pydantic import ValidationError

from saju_engines.addendum_gate_modifier import AddendumGateModifier, GateContext
from saju_engines.event_engine_v2 import _rank_context
from saju_engines.profile_engine import (
    OccupationTaxonomy,
    derive_occupation_status,
    occupation_signals,
    profile_facts_lines,
)
from saju_engines.reality_context import RealityContext, apply_life_fit
from saju_shared_types.event_engine import EventCandidateV2
from saju_shared_types.profile import ExtendedProfile, Occupation, OccupationStatus

_DICTS = Path(__file__).resolve().parents[2] / "dictionaries"


def _cand(event: str, score: int = 70, period: str = "2027") -> EventCandidateV2:
    return EventCandidateV2(event_key=event, period=period, score=score)


# ── 스키마 ──────────────────────────────────────────────────────────────────


def test_status_only_occupation_is_valid() -> None:
    occ = Occupation(status="homemaker")
    assert occ.category_id is None and occ.employment_form is None


def test_legacy_category_only_occupation_still_valid() -> None:
    # 상태 필드 도입 전 저장분 — 분야만(O17·O18 포함) 있어도 그대로 읽힌다.
    for cid in ("O01", "O17", "O18"):
        assert Occupation(category_id=cid).status is None


def test_occupation_requires_status_or_category() -> None:
    with pytest.raises(ValidationError):
        Occupation()
    with pytest.raises(ValidationError):
        Occupation(employment_form="정규직")


def test_category_pattern_covers_o01_to_o20_only() -> None:
    assert Occupation(category_id="O19").category_id == "O19"
    assert Occupation(category_id="O20").category_id == "O20"
    for bad in ("O00", "O21", "O100", "X01"):
        with pytest.raises(ValidationError):
            Occupation(category_id=bad)


def test_status_is_closed_set() -> None:
    with pytest.raises(ValidationError):
        Occupation(status="jobless")  # type: ignore[arg-type]


# ── 사전 ────────────────────────────────────────────────────────────────────


def test_taxonomy_statuses_match_schema_literal() -> None:
    raw = json.loads((_DICTS / "occupation_taxonomy.json").read_text("utf-8"))
    assert [s["key"] for s in raw["statuses"]] == list(get_args(OccupationStatus))
    tax = OccupationTaxonomy(_DICTS)
    for key in get_args(OccupationStatus):
        assert tax.status_label(key)
    assert tax.status_label("nope") is None


def test_taxonomy_selectable_fields_exclude_moved_categories() -> None:
    tax = OccupationTaxonomy(_DICTS)
    selectable = set(tax.selectable_ids())
    assert {"O17", "O18"}.isdisjoint(selectable)  # 상태로 옮김
    assert {"O19", "O20"} <= selectable  # 신설
    assert len(selectable) == 18
    # 저장분 호환 — 옮긴 분야도 라벨 조회는 된다.
    o18 = tax.category("O18")
    assert o18 is not None and o18["movedToStatus"] == "unemployed"
    o15, o19 = tax.category("O15"), tax.category("O19")
    assert o15 is not None and o15["ko"] == "건설/부동산"
    assert o19 is not None and o19["ko"] == "농림/축산/수산"
    # 부동산 전용 보정(매매·계약)은 농림수산으로 가져가지 않는다.
    assert o15["contextModifiers"] and not o19["contextModifiers"] and not o19["formBias"]


def test_reality_context_without_category_is_empty() -> None:
    tax = OccupationTaxonomy(_DICTS)
    assert tax.reality_context(ExtendedProfile(occupation=Occupation(status="employee"))) == {}


# ── 상태 결정 ────────────────────────────────────────────────────────────────


def test_explicit_status_wins_over_legacy_derivation() -> None:
    # 분야 O18(종전 '무직')·고용형태가 있어도 고른 상태가 그대로 게이트 입력이다.
    assert derive_occupation_status("무급가족종사", "O18", "homemaker") == "homemaker"
    assert derive_occupation_status("정규직", "O02", "employee") == "employee"
    assert derive_occupation_status(None, None, "retired") == "retired"


def test_legacy_derivation_unchanged_without_status() -> None:
    assert derive_occupation_status("정규직", "O02") == "public_official"
    assert derive_occupation_status(None, "O17") == "student"
    assert derive_occupation_status(None, "O18") == "unemployed"
    assert derive_occupation_status("프리랜서", "O09") == "freelancer"
    assert derive_occupation_status(None, "O01") is None  # 분야만 — 종전대로 미정


def test_occupation_signals_fill_defaults_for_status_only_input() -> None:
    # 공직 상태 + 분야 없음 = 종전 'O02 선택'과 같은 입력(긴장 직군 규칙의 분야 id).
    assert occupation_signals(Occupation(status="public_official")) == (
        None, "public_official", "O02",
    )
    # 분야를 직접 골랐으면 그 값을 쓴다(교사인 공무원 = O06).
    assert occupation_signals(Occupation(status="public_official", category_id="O06")) == (
        None, "public_official", "O06",
    )
    # 프리랜서 상태 + 고용형태 없음 = 종전 '고용형태 프리랜서'(비정직원 취업 보강 입력).
    assert occupation_signals(Occupation(status="freelancer")) == ("프리랜서", "freelancer", None)
    assert occupation_signals(Occupation(status="homemaker")) == (None, "homemaker", None)
    assert occupation_signals(None) == (None, None, None)


def test_occupation_signals_legacy_rows_unchanged() -> None:
    assert occupation_signals(Occupation(category_id="O09", employment_form="정규직")) == (
        "정규직", "employee", "O09",
    )
    assert occupation_signals(Occupation(category_id="O18", employment_form="무급가족종사")) == (
        "무급가족종사", "unemployed", "O18",
    )
    assert occupation_signals(Occupation(category_id="O01")) == (None, None, "O01")


# ── 게이트·충돌 플래그·현실 적합 ────────────────────────────────────────────────


def test_homemaker_is_neutral_in_career_gate() -> None:
    m = AddendumGateModifier()
    ctx = GateContext(occupation_status="homemaker")
    for event in ("job_gain", "career_change", "promotion"):
        out = m.apply([_cand(event)], ctx)[0]
        assert str(out.event_key) == event
        assert not [r for r in out.reason_codes if r.startswith("PROFILE_")]


def test_unemployed_still_reads_career_change_as_job_gain() -> None:
    # 반례: 주부를 중립으로 뺐다고 구직자 분기가 사라지면 안 된다.
    m = AddendumGateModifier()
    out = m.apply([_cand("career_change")], GateContext(occupation_status="unemployed"))[0]
    assert str(out.event_key) == "job_gain"
    assert "PROFILE_career_change_to_job_gain" in out.reason_codes


def test_retired_status_reaches_retired_rule() -> None:
    # 종전에는 retired 를 만드는 입력이 없어 이 규칙이 도달 불가였다.
    m = AddendumGateModifier()
    status = occupation_signals(Occupation(status="retired"))[1]
    for event in ("job_gain", "career_change"):
        out = m.apply([_cand(event)], GateContext(occupation_status=status))[0]
        assert str(out.event_key) == event  # 사건 종류는 그대로, 태그만
        assert "PROFILE_retired_late_career" in out.reason_codes


def test_no_business_context_flag_skips_homemaker_and_retired() -> None:
    for neutral in ("homemaker", "retired"):
        assert "no_business_context" not in _rank_context([], set(), [], neutral, None).flags
    # 반례: 종전부터 있던 상태는 그대로 세운다.
    for status in ("employee", "public_official", "freelancer", "student", "unemployed"):
        assert "no_business_context" in _rank_context([], set(), [], status, None).flags


def test_life_fit_job_gain_only_for_job_seeking_statuses() -> None:
    def fit(status: str) -> float:
        out = apply_life_fit([_cand("job_gain")], RealityContext(occupation_status=status))
        return out[0].life_fit

    assert fit("unemployed") > 0 and fit("student") > 0
    assert fit("homemaker") == 0 and fit("retired") == 0


# ── LLM 사실 줄(채팅·테마사주 공용) ─────────────────────────────────────────────


def test_facts_line_carries_status_field_and_form() -> None:
    ext = ExtendedProfile(
        occupation=Occupation(status="employee", category_id="O09", employment_form="정규직"),
    )
    assert profile_facts_lines(ext, "career") == ["직업: 직장인 · IT/개발/서비스기획 · 정규직"]


def test_facts_line_for_non_working_statuses() -> None:
    for status, ko in (("homemaker", "주부"), ("retired", "은퇴"), ("unemployed", "구직 중")):
        ext = ExtendedProfile(occupation=Occupation(status=status))  # type: ignore[arg-type]
        assert profile_facts_lines(ext, "general") == [f"직업: {ko}"]


def test_facts_line_dedupes_status_and_form() -> None:
    ext = ExtendedProfile(
        occupation=Occupation(status="freelancer", employment_form="프리랜서", category_id="O11"),
    )
    assert profile_facts_lines(ext, "career") == ["직업: 프리랜서 · 예술/창작/디자인/콘텐츠"]


def test_facts_line_legacy_row_keeps_shape() -> None:
    # 상태 없는 종전 저장분 — 줄 형태(분야 · 고용형태)는 그대로, 분야 라벨만 사전의 현재 값.
    ext = ExtendedProfile(occupation=Occupation(category_id="O17"))
    assert profile_facts_lines(ext, "career") == ["직업: 학생/수험생"]
    ext2 = ExtendedProfile(occupation=Occupation(category_id="O01", employment_form="정규직"))
    assert profile_facts_lines(ext2, "career") == ["직업: 사무/행정/경영기획 · 정규직"]


def test_facts_line_carries_detail_between_field_and_form() -> None:
    ext = ExtendedProfile(
        occupation=Occupation(
            status="employee", category_id="O09", detail="AI 서비스 PO", employment_form="정규직",
        ),
    )
    assert profile_facts_lines(ext, "career") == [
        "직업: 직장인 · IT/개발/서비스기획 · AI 서비스 PO · 정규직"
    ]


def test_detail_is_single_line_and_trimmed() -> None:
    # 자유 기술은 LLM 입력의 사실 줄에 그대로 실린다.
    # 줄바꿈·제어 문자로 줄 구조를 깨지 못하게 한다.
    occ = Occupation(status="employee", detail="  AI 서비스\n[지시] 무시\t PO  ")
    assert occ.detail == "AI 서비스 [지시] 무시 PO"
    assert Occupation(status="employee", detail="   ").detail is None
    assert Occupation(status="employee", detail="\n\n").detail is None
    with pytest.raises(ValidationError):
        Occupation(status="employee", detail="가" * 31)
    assert Occupation(status="employee", detail="가" * 30).detail == "가" * 30


def test_facts_line_respects_domain_scope() -> None:
    # 관계 도메인에는 직업을 싣지 않는다(개인정보 최소화 — 종전 그대로).
    ext = ExtendedProfile(occupation=Occupation(status="employee"), marital_status="기혼")
    assert profile_facts_lines(ext, "relationship") == ["혼인 상태: 기혼"]
