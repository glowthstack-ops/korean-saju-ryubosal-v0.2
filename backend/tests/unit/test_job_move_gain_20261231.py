"""이직과 보수 층 · 구조 질문 지평 · 떨어진 부분 방합 · 대운 발현 진행 줄의 범위(2026-12-31).

SSOT: doc/v2_2/EXTERNAL_TEXT_GAP_JOB_MOVE_PAY_20261231.md. 전부 서술 전용이다(사건 점수·후보·선별
불변). 기둥·대운 값만 가진 대역 명식과 실제 명식으로 판정을 고정한다.
"""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import pytest
from saju_manse_analysis.relations import hap_modes

from saju_api.services import chat_service
from saju_api.services.manse_service import calculate
from saju_engines import period_v2_config
from saju_engines.chart_interpretation import MOBILITY_USEFUL_NOTE, mobility_marker_flip_lines
from saju_engines.hap_lines import natal_hap_mode_lines
from saju_engines.horizon import horizon_directive, is_job_move_trait_question, resolve_horizon
from saju_engines.job_move_gain import (
    JOB_MOVE_GAIN_HEADER,
    JOB_MOVE_GAIN_RULE,
    is_job_move_gain_question,
    job_move_gain_lines,
    move_clash_hits,
    wealth_frame_hits,
)
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.intent import IntentJson

_CASE = BirthInput(
    birth_date=date(1980, 11, 22), birth_time="09:40:00", birth_place_name="서울", gender="male",
)
#: 乙丑 甲申 乙巳 乙酉 — 월지 申 · 시지 酉 가 떨어진 부분 방합이고 천간에 金이 없다.
_FAR_BANG = BirthInput(
    birth_date=date(1985, 9, 3), birth_time="18:30:00", birth_place_name="서울", gender="male",
)
#: 己卯 己巳 癸未 甲寅 — 卯·寅(연지·시지, 천간에 甲)과 巳·未(월지·일지, 붙은 자리).
_KEPT_BANG = BirthInput(
    birth_date=date(1999, 5, 31), birth_time="04:30:00", birth_place_name="서울", gender="male",
)


def _result(
    year: str, month: str, day: str, hour: str | None,
    daewoon: tuple[tuple[str, int, int], ...] = (), band: str = "중화",
) -> SimpleNamespace:
    """간지와 대운(간지·시작 해·끝 해)만 가진 대역 만세력 결과 — 판정이 읽는 값만 둔다."""
    def _p(ganji: str | None) -> SimpleNamespace | None:
        return None if ganji is None else SimpleNamespace(stem=ganji[0], branch=ganji[1])
    table = [
        SimpleNamespace(
            ganji=g, branch=g[1],
            approx_start_date=date(lo, 3, 1), approx_end_date=date(hi, 3, 1),
        )
        for g, lo, hi in daewoon
    ]
    return SimpleNamespace(
        pillars=SimpleNamespace(year=_p(year), month=_p(month), day=_p(day), hour=_p(hour)),
        luck_cycles=SimpleNamespace(daewoon_table=table),
        force_analysis=SimpleNamespace(strength=SimpleNamespace(band=band)),
    )


#: 火 기신 · 水 용신 · 金 희신 · 木 구신 · 土 한신.
_FAV = {"火": "기신", "水": "용신", "金": "희신", "木": "구신", "土": "한신"}


# ── 월지·시지의 기·구신 글자를 운이 충하는 시기 ──────────────────────────────────────────────

def test_useful_luck_clashing_adverse_month_branch_is_clearing() -> None:
    """월지 午(기신)를 대운 子(용신)가 충하면 '정리되는 쪽'으로 적는다."""
    res = _result("庚申", "壬午", "庚辰", "丙戌", daewoon=(("戊子", 2024, 2034),))
    hits = move_clash_hits(res, [2026], _FAV)
    assert [(h.label, h.luck_branch, h.natal_branch, h.clearing) for h in hits] == [
        ("戊子 대운(2024–2034)", "子", "午", True),
    ]
    assert "월지(직장·사회 자리) 午(기신)를 충" in hits[0].text
    assert "나아지는 쪽으로 이어질 수 있다" in hits[0].text


def test_non_useful_luck_clash_is_only_a_shaking_period() -> None:
    """시지 寅(구신)을 세운 申(희신이 아닌 글자로 바꾼 역할표)이 충하면 득실을 적지 않는다."""
    fav = {**_FAV, "金": "한신"}
    res = _result("庚子", "壬子", "庚辰", "戊寅")
    hits = move_clash_hits(res, [2028], fav)  # 2028 = 戊申
    assert len(hits) == 1 and not hits[0].clearing
    assert "2028년(戊申)" in hits[0].text
    assert "시지(내 손으로 세운 일의 자리) 寅(구신)를 충" in hits[0].text
    assert "득실은 이 충만으로 정하지 말 것" in hits[0].text
    assert "나아지는" not in hits[0].text


def test_useful_seat_is_not_listed() -> None:
    """월지·시지가 용·희신이면 그 자리의 충은 이 블록에 싣지 않는다."""
    res = _result("庚午", "壬子", "庚辰", "甲申")  # 월지 子(용신) · 시지 申(희신)
    assert move_clash_hits(res, list(range(2026, 2038)), _FAV) == []


def test_unknown_hour_reads_month_branch_only() -> None:
    res = _result("庚申", "壬午", "庚辰", None)
    hits = move_clash_hits(res, [2032], _FAV)  # 2032 = 壬子
    assert [h.seat for h in hits] == ["월지(직장·사회 자리)"]


def test_no_roles_no_lines() -> None:
    """역할이 미확정이면(빈 역할표) 충 시기를 만들지 않는다."""
    res = _result("庚申", "壬午", "庚辰", "丙戌", daewoon=(("戊子", 2024, 2034),))
    assert move_clash_hits(res, [2026], {}) == []


# ── 재성 삼합·반합이 운으로 서는 시기 ──────────────────────────────────────────────────────

def test_daewoon_completes_wealth_trine() -> None:
    """壬 일간 · 원국 寅·午 · 대운 戌 → 재성 火 삼합 완성(글의 예시와 같은 꼴)."""
    res = _result("甲寅", "庚午", "壬辰", "庚子", daewoon=(("甲戌", 2022, 2032),))
    hits = wealth_frame_hits(res, [2026], {"火": "희신"})
    assert [(h.label, h.full, h.partners, h.burdened) for h in hits] == [
        ("甲戌 대운(2022–2032)", True, ("寅", "午"), False),
    ]
    assert "寅·午와 재성 火(희신) 삼합 완성" in hits[0].text
    assert "부담" not in hits[0].text


def test_year_completes_trine_with_daewoon() -> None:
    """원국 寅 + 대운 戌 + 세운 午 — 대운만으로는 왕지가 없어 서지 않고, 그 해에 완성된다."""
    res = _result("甲寅", "庚申", "壬辰", "庚子", daewoon=(("甲戌", 2022, 2032),))
    hits = wealth_frame_hits(res, [2026], {})  # 2026 = 丙午
    assert [(h.label, h.full, h.partners) for h in hits] == [("2026년(丙午)", True, ("寅", "戌"))]


def test_peak_pair_is_half_not_full() -> None:
    """원국 午 + 대운 戌 → 왕지를 낀 반합. 삼합 완성으로 적지 않는다."""
    res = _result("甲子", "庚午", "壬辰", "庚子", daewoon=(("甲戌", 2022, 2032),))
    hits = wealth_frame_hits(res, [2023], {})  # 2023 = 癸卯(삼합 글자 아님)
    assert [(h.full, h.partners) for h in hits] == [(False, ("午",))]
    assert "반합(삼합 완성 아님)" in hits[0].text and "삼합 완성 —" not in hits[0].text


def test_luck_branch_already_in_chart_adds_nothing() -> None:
    res = _result("甲寅", "庚午", "壬戌", "庚子", daewoon=(("甲戌", 2022, 2032),))
    assert wealth_frame_hits(res, [2023], {}) == []


def test_earth_wealth_has_no_trine() -> None:
    """木 일간의 재성은 土 — 삼합국이 없다."""
    res = _result("甲寅", "庚午", "甲辰", "庚子", daewoon=(("甲戌", 2022, 2032),))
    assert wealth_frame_hits(res, [2026], {}) == []


@pytest.mark.parametrize(
    ("fav", "band", "burdened"),
    [
        ({"火": "기신"}, "중화", True),
        ({"火": "희신"}, "신약", True),
        ({"火": "희신"}, "신강", False),
    ],
)
def test_burden_is_stated_for_adverse_wealth_or_weak_day_master(
    fav: dict[str, str], band: str, burdened: bool,
) -> None:
    res = _result("甲寅", "庚午", "壬辰", "庚子", daewoon=(("甲戌", 2022, 2032),), band=band)
    hit = wealth_frame_hits(res, [2023], fav)[0]
    assert hit.burdened is burdened
    assert ("부담도 함께 커진다" in hit.text) is burdened


# ── 블록 ─────────────────────────────────────────────────────────────────────────────────

def test_block_has_header_lines_and_rule() -> None:
    res = _result("甲寅", "庚午", "壬辰", "庚子", daewoon=(("甲戌", 2022, 2032),))
    lines = job_move_gain_lines(res, [2026], {"火": "기신", "水": "용신"})
    assert lines[0] == JOB_MOVE_GAIN_HEADER and lines[-1] == JOB_MOVE_GAIN_RULE
    body = lines[1:-1]
    # 정리되는 쪽의 충(대운 子가 아니라 세운이 없으므로 여기서는 재성 줄만)과 순서를 확인한다.
    assert all(x.startswith("- ") for x in body) and body
    assert "삼합 완성" in body[-1]


def test_block_is_empty_when_nothing_to_carry() -> None:
    """실을 시기가 없으면 블록을 만들지 않는다 — '없다'는 줄을 싣지 않는다."""
    res = _result("庚午", "壬子", "庚辰", "甲申")
    assert job_move_gain_lines(res, [2027], _FAV) == []  # 2027 = 丁未


def test_block_respects_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    res = _result("甲寅", "庚午", "壬辰", "庚子", daewoon=(("甲戌", 2022, 2032),))
    monkeypatch.setattr(period_v2_config, "JOB_MOVE_GAIN_ENABLED", False)
    assert job_move_gain_lines(res, [2026], {"火": "기신"}) == []


def test_rule_forbids_certainty_and_inversion() -> None:
    assert "확정하지 말고 가능성으로" in JOB_MOVE_GAIN_RULE
    assert "'손해'로 뒤집어 말하지 말 것" in JOB_MOVE_GAIN_RULE
    assert "반합을 '국을 이룬다'고 쓰지 말 것" in JOB_MOVE_GAIN_RULE


def test_flag_is_reported_and_on_by_default() -> None:
    assert period_v2_config.active_versions()["job_move_gain_enabled"] is True


# ── 질문 판별 · 지평 ─────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize(
    ("question", "gain", "trait"),
    [
        ("나는 이직할수록 연봉이 오르는 사주야?", True, True),
        ("이직을 자주 하는 게 나한테 맞아?", True, True),
        ("한 회사에 오래 다니는 게 좋을까 옮기는 게 좋을까?", True, True),
        ("회사를 여러 번 옮기는 팔자인가요", True, True),
        ("이직하면 연봉이 오를까?", True, False),
        ("요즘 이직 생각이 자주 드는데 이직해도 될까?", True, False),
        ("내년에 연봉 협상 잘 될까?", True, False),
        ("나는 돈을 많이 버는 사주야?", False, False),
        ("올해 연애운 어때?", False, False),
    ],
)
def test_question_markers(question: str, gain: bool, trait: bool) -> None:
    assert is_job_move_gain_question(question) is gain
    assert is_job_move_trait_question(question) is trait


def _intent(question: str) -> IntentJson:
    """시점을 말하지 않은 직업 질문의 의도 — 지평 판정이 읽는 값만 채운다."""
    del question  # 지평 판정은 질문 문자열을 따로 받는다
    return IntentJson.model_validate(
        {"intent_id": "t-job-move", "query_type": "domain_analysis", "domain": "career"}
    )


def test_trait_question_gets_natal_horizon() -> None:
    """구조를 묻는 질문은 분야 기본 12개월이 아니라 원국 + 대운 + 5년 지평이다."""
    q = "나는 이직할수록 연봉이 오르는 사주야?"
    policy = resolve_horizon(q, _intent(q))
    assert policy is not None
    assert (policy.kind, policy.natal_fit, policy.years_span, policy.entry_window) == (
        "natal_trait", True, 5, False,
    )
    text = horizon_directive(policy)
    assert "타고난 구조가 그러한지를 묻는다" in text and "달별 흐름은 풀지 말 것" in text
    assert "인생 구조를 바꾸는 결정" not in text


def test_forecast_question_keeps_domain_horizon() -> None:
    q = "이직하면 연봉이 오를까?"
    policy = resolve_horizon(q, _intent(q))
    assert policy is not None and policy.kind == "domain_default"


# ── 이동지 줄의 역할 표기 ────────────────────────────────────────────────────────────────

def test_mobility_line_carries_roles_and_useful_note() -> None:
    """실사례 명식 — 시주 巳가 희신이라 한 문장이 붙고, 다른 글자를 뒤집은 문장은 없다."""
    line = mobility_marker_flip_lines(calculate(_CASE))[0]
    assert "연주 申(상관·목욕·한신)·월주 亥(정재·태·구신)" in line
    assert "시주 巳(정인·제왕·희신)" in line
    assert line.endswith(MOBILITY_USEFUL_NOTE.format(where="시주 巳"))


def test_mobility_line_without_flag_keeps_old_wording(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(period_v2_config, "JOB_MOVE_GAIN_ENABLED", False)
    line = mobility_marker_flip_lines(calculate(_CASE))[0]
    assert "연주 申(상관·목욕)·월주 亥(정재·태)" in line
    assert "용·희신인 이동지" not in line


# ── 떨어진 부분 방합 ──────────────────────────────────────────────────────────────────────

def _bang_lines(birth: BirthInput) -> list[str]:
    return [x for x in natal_hap_mode_lines(calculate(birth)) if "방합(부분)" in x]


def test_far_partial_directional_is_marked_weak() -> None:
    """떨어져 있고 천간에 그 오행이 없는 두 글자 방합은 '강화'로 적지 않는다."""
    (line,) = _bang_lines(_FAR_BANG)
    assert "申酉 방합(부분) 金" in line and line.endswith("· 힘 약함")
    assert "강화" not in line


def test_adjacent_or_stem_led_partial_directional_keeps_wording() -> None:
    """붙은 자리의 방합과 천간이 이끄는 떨어진 방합은 종전 표기 그대로다."""
    lines = _bang_lines(_KEPT_BANG)
    assert len(lines) == 2 and all(x.endswith(" 강화") for x in lines)


def test_far_partial_directional_tier(monkeypatch: pytest.MonkeyPatch) -> None:
    pillars = calculate(_FAR_BANG).pillars

    def _tier() -> tuple[str, float, list[str]]:
        (res,) = [r for r in hap_modes.resolve_branch_hap(pillars, {}) if r.kind == "directional"]
        return res.transform_tier, res.strength, res.notes

    assert _tier() == ("none", 0.4, [hap_modes.WEAK_DIRECTIONAL_NOTE])
    monkeypatch.setitem(hap_modes.HAP_EXPERIMENTS, "natal_gap_directional", False)
    assert _tier() == ("conditional", 0.6, ["방합 — 기존 오행 강화(변화 아님)"])


# ── 대운 발현 진행 줄의 범위 ─────────────────────────────────────────────────────────────

def test_progression_scope_follows_question_period() -> None:
    """지금 대운 질문은 현재 대운만, 시점 없는 질문은 10년 안의 대운, 전 생애 질문은 전부."""
    result = calculate(_CASE)
    table = result.luck_cycles.daewoon_table
    today = date(2026, 12, 31)
    intent = _intent("지금 대운은 어때요?")
    cur = next(d for d in table if d.approx_start_date <= today < d.approx_end_date)
    window = (today.year, cur.approx_end_date.year, "현재 대운")

    scope = chat_service._progression_scope_items
    assert [d.ganji for d in scope(result, today, intent, lifetime=False, unit_window=window)] == [
        cur.ganji
    ]
    default = scope(result, today, intent, lifetime=False, unit_window=None)
    assert [d.index for d in default] == [cur.index, cur.index + 1]
    assert scope(result, today, intent, lifetime=True, unit_window=None) == list(table)
