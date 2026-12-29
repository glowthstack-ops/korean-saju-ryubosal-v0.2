"""격국 문맥 교정(2026-12-08 데굴님 승인) — 일간 합은 합거가 아님 · 정관격 식신견관 · 살중 문구.

1. 정관 합거(officer_combined_away)는 일간이 한쪽인 합(本身之合)을 세지 않는다. 음간은 정관이
   늘 일간과 합하는 짝이라, 세면 정관이 투출한 음간 정관격이 모두 파격으로 잡혔다.
   반례: 식신·비견처럼 일간이 아닌 글자와의 합은 그대로 합거다.
2. 운파격 규칙표의 정관격 파격 십성에 식신이 들어간다(구응은 상관견관과 같다).
   반례: 편관격의 식신(식신제살)은 파격이 아니다.
3. 살중용인·살중용식은 관살 전체의 압력으로 서므로 문구가 '편관'을 단정하지 않고, 드러난
   편관이 없으면 근거 줄에 밝힌다. 반례: 편관이 드러난 원국에는 그 줄이 붙지 않는다.
4. 정관격에서는 편인+식신을 편인도식으로 세지 않고, 식신+정관을 식신견관(구응 인성·재성)으로
   잡는다. 반례: 식신격·편관격의 편인도식은 그대로이고, 정관이 이미 합거로 잡힌 정관격에는
   식신견관을 겹쳐 세지 않는다.
   식신견관은 구조 패턴 줄(SIKSIN_GYEONGWAN, 사전 1.4.2)로도 나간다 — 정관격 전용.
5. 원국 구응 묶임 — 원국 천간에 병·약이 함께 있고 운 천간이 천간의 약을 전부 합으로 묶으면
   서술 표지(근거 코드)만 남긴다. 반례: 약을 묶지 않는 운, 약 일부만 묶이는 구조, 병이 지지에만
   있는 원국, 격 이름 없는 호출. 점수·기여 항목은 바뀌지 않는다.
6. 근거 코드 한글 분류는 가장 긴 접두어로 고른다 — 구응 손상 코드가 "원국 구응 없음" 라벨로
   나가던 결함. 반례: 구응 손상이 아닌 운 파격 코드는 종전 라벨 그대로.

명식은 모두 무작위 날짜에서 고른 합성 사례다(실제 인물 아님).
"""

from __future__ import annotations

import dataclasses
import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from saju_manse_analysis.structure.luck_geok_break import break_rules_for, geok_break
from saju_manse_analysis.structure.luck_structure_flags import (
    LuckStructureFlags,
    resolve_luck_structure_flags,
)

from saju_api.services.manse_service import calculate, luck_months
from saju_engines import EventEngineV2, event_engine_v2, llm_event_serializer, period_v2_config
from saju_engines.llm_event_serializer import reason_codes_ko
from saju_engines.structure_patterns import (
    NO_REVEALED_KILLING_NOTE,
    detect_structure_patterns,
)
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.event_engine import EventCandidateV2
from saju_shared_types.ganji_calendar import GanjiLevel
from saju_shared_types.manse_result import ManseV2Result

_DICTS = Path(__file__).resolve().parents[2] / "dictionaries"


def _chart(birth_date: str, birth_time: str, gender: str = "male") -> ManseV2Result:
    """서울 출생 합성 명식 1건을 계산한다."""
    return calculate(BirthInput(
        birth_date=birth_date, birth_time=birth_time, birth_place_name="서울", gender=gender,
    ))


@pytest.mark.parametrize(
    ("birth_date", "birth_time"),
    [
        ("1999-05-13", "08:30"),  # 己卯 己巳 乙丑 庚辰 — 일간 乙 + 시간 庚(정관)
        ("1979-12-06", "04:30"),  # 己未 乙亥 丁未 壬寅 — 일간 丁 + 시간 壬(정관)
    ],
)
def test_officer_combining_with_day_master_is_not_hapgeo(
    birth_date: str, birth_time: str,
) -> None:
    """정관이 일간과만 합하는 정관격은 '정관 합거' 파격이 아니다."""
    r = _chart(birth_date, birth_time)
    assert r.geokguk is not None and r.geokguk.main_structure == "정관격"
    assert r.structure_analysis is not None
    day_combos = [
        i for i in r.structure_analysis.interactions
        if i.relation_type == "stem_combination" and "day" in i.positions
    ]
    assert day_combos  # 일간과 정관의 합은 관계로는 그대로 남는다(판정만 합거에서 뺀다)
    assert r.geokguk.evaluation is not None
    assert "officer_combined_away" not in r.geokguk.evaluation.damage_types


@pytest.mark.parametrize(
    ("birth_date", "birth_time"),
    [
        ("1975-04-12", "10:30"),  # 乙卯 庚辰 戊子 丁巳 — 월간 庚(식신)이 연간 乙(정관)과 합
        ("2007-09-06", "02:30"),  # 丁亥 戊申 癸卯 癸丑 — 시간 癸(비견)가 월간 戊(정관)와 합
    ],
)
def test_officer_combined_by_other_stem_is_still_hapgeo(
    birth_date: str, birth_time: str,
) -> None:
    """반례 — 일간이 아닌 글자가 정관을 합하면 종전대로 합거다."""
    r = _chart(birth_date, birth_time)
    assert r.geokguk is not None and r.geokguk.main_structure == "정관격"
    assert r.geokguk.evaluation is not None
    assert "officer_combined_away" in r.geokguk.evaluation.damage_types


def test_far_apart_officer_combination_is_not_hapgeo() -> None:
    """반례 — 연간–시간처럼 멀리 떨어진 합은 정관 합거로 세지 않는다(2026-12-30 인접 점검 4단계).

    甲辰 丁丑 壬午 己酉 — 연간 甲(식신)과 시간 己(정관)의 합. 합거가 아니므로 식신견관이 선다.
    """
    r = _chart("1965-01-28", "19:30")
    assert r.geokguk is not None and r.geokguk.main_structure == "정관격"
    assert r.geokguk.evaluation is not None
    assert "officer_combined_away" not in r.geokguk.evaluation.damage_types
    assert "shiksin_attacks_officer" in _failures(r)


def test_geok_break_officer_pattern_includes_food() -> None:
    """정관격에 식신 운이 오면 식신견관 — 원국에 인성·재성이 있으면 '경향'(구응)."""
    bare = geok_break("정관격", ["식신"], ["비견"])
    assert [(b.pattern, b.rescued) for b in bare] == [("식신견관", False)]
    rescued = geok_break("정관격", ["식신"], ["편인", "비견"])
    assert rescued[0].rescued and rescued[0].rescue_evidence == "편인"
    # 상관·식신이 함께 오면 구조 이름이 갈린다(상관견관 / 식신견관).
    both = geok_break("정관격", ["상관", "식신"], [])
    assert {b.pattern for b in both} == {"상관견관", "식신견관"}


def test_geok_break_food_is_not_a_breaker_outside_officer_pattern() -> None:
    """반례 — 편관격의 식신(식신제살)·재격의 식신(식신생재)은 파격 십성이 아니다."""
    assert geok_break("편관격", ["식신"], []) == []
    assert geok_break("정재격", ["식신"], []) == []
    assert geok_break("상관격", ["식신"], []) == []


def test_food_break_reason_shares_dictionaries_with_shangguan() -> None:
    """식신견관 근거 코드는 상관견관과 같은 사건 유형·같은 기회 감쇠 규칙을 탄다."""
    types = json.loads((_DICTS / "event_process_types.json").read_text("utf-8"))
    blob = json.dumps(types, ensure_ascii=False)
    assert blob.count('"格_운파격_식신견관"') == blob.count('"格_운파격_상관견관"') >= 1
    career = json.loads((_DICTS / "opportunities" / "career.json").read_text("utf-8"))
    prefixes = [
        rule.get("reasonPrefix") for item in career["items"]
        for rule in item.get("dampenerRules", [])
    ]
    assert prefixes.count("格_운파격_식신견관") == prefixes.count("格_운파격_상관견관") >= 1


def test_saljung_wording_does_not_assert_killing_star() -> None:
    """드러난 편관이 없는 원국의 살중용인 — 문구는 관살, 근거 줄에 '편관 없음'."""
    r = _chart("1979-12-06", "04:30")
    assert r.force_analysis is not None
    assert r.force_analysis.ten_gods.raw_visible.get("편관", 0.0) == 0.0
    hit = [d for d in detect_structure_patterns(r) if d.pattern_id == "SALJUNG_YONGIN"]
    assert hit, "관다신약 + 인성 구제 명식 — 살중용인이 서야 한다"
    assert NO_REVEALED_KILLING_NOTE in hit[0].evidence
    assert "압박(관살)" in hit[0].llm_line and "압박(편관)" not in hit[0].llm_line
    assert all("편관(칠살) 과중" not in e for e in hit[0].evidence)


def test_saljung_note_absent_when_killing_star_is_revealed() -> None:
    """반례 — 편관이 드러난 원국에는 '편관 없음' 줄이 붙지 않는다."""
    r = _chart("1990-03-15", "14:30", "female")
    hit = [d for d in detect_structure_patterns(r) if d.pattern_id == "SALJUNG_YONGIN"]
    assert hit
    assert NO_REVEALED_KILLING_NOTE not in hit[0].evidence


def _failures(r: ManseV2Result) -> dict[str, bool]:
    """격국 평가의 파격 type → 구제 여부."""
    assert r.geokguk is not None and r.geokguk.evaluation is not None
    return {str(f["type"]): bool(f["rescued"]) for f in r.geokguk.evaluation.failures}


def test_officer_pattern_reads_food_as_the_disease_not_the_indirect_seal() -> None:
    """정관격의 편인+식신은 편인도식이 아니다 — 식신이 병, 인성이 구응(식신견관·구제)."""
    # 己未 乙亥 丁未 壬寅 — 연간 己(식신)·월간 乙(편인)·시간 壬(정관)
    r = _chart("1979-12-06", "04:30")
    assert r.geokguk is not None and r.geokguk.main_structure == "정관격"
    fs = _failures(r)
    assert "pyeonin_dosik" not in fs
    assert fs.get("shiksin_attacks_officer") is True


def test_officer_pattern_food_without_seal_or_wealth_is_unrescued() -> None:
    """인성·재성이 없는 정관격의 식신견관은 구제되지 않은 파격이다."""
    r = _chart("1989-02-01", "05:30")  # 戊辰 乙丑 壬辰 壬寅 — 寅(식신)·丑(정관), 金·火 없음
    assert r.geokguk is not None and r.geokguk.main_structure == "정관격"
    assert _failures(r).get("shiksin_attacks_officer") is False


@pytest.mark.parametrize(
    ("birth_date", "birth_time", "geok"),
    [
        ("1964-11-27", "13:30", "식신격"),  # 甲辰 乙亥 庚辰 壬午 — 식신격의 편인(辰 戊)+식신(壬)
        ("1955-04-11", "15:30", "편관격"),  # 乙未 庚辰 壬寅 戊申 — 편관격의 편인(庚)+식신(寅 甲)
    ],
)
def test_indirect_seal_break_stays_outside_officer_pattern(
    birth_date: str, birth_time: str, geok: str,
) -> None:
    """반례 — 정관격이 아니면 편인도식은 종전대로 서고, 식신견관은 서지 않는다."""
    r = _chart(birth_date, birth_time)
    assert r.geokguk is not None and r.geokguk.main_structure == geok
    fs = _failures(r)
    assert "pyeonin_dosik" in fs
    assert "shiksin_attacks_officer" not in fs


def test_food_break_not_double_counted_when_officer_is_combined_away() -> None:
    """반례 — 식신(庚)이 정관(乙)을 합거한 정관격은 합거 하나로만 센다."""
    r = _chart("1975-04-12", "10:30")  # 乙卯 庚辰 戊子 丁巳
    fs = _failures(r)
    assert "officer_combined_away" in fs
    assert "shiksin_attacks_officer" not in fs


def test_food_break_is_emitted_as_a_structure_pattern_line() -> None:
    """정관격의 식신견관은 구조 패턴 줄로 나가고, 편인도식·재제효인 줄은 서지 않는다."""
    r = _chart("1979-12-06", "04:30")
    by_id = {d.pattern_id: d for d in detect_structure_patterns(r)}
    hit = by_id.get("SIKSIN_GYEONGWAN")
    assert hit is not None and hit.name_ko == "식신견관"
    assert hit.strength == 0.5  # 인성이 받쳐 구제된 쪽
    assert "식신+정관" in hit.evidence
    assert "PYEONIN_DOSIK" not in by_id and "JAEJE_HYOIN" not in by_id
    bare = {d.pattern_id: d for d in detect_structure_patterns(_chart("1989-02-01", "05:30"))}
    assert bare["SIKSIN_GYEONGWAN"].strength == 0.75  # 인성·재성 없음


def test_food_pattern_line_absent_outside_officer_pattern() -> None:
    """반례 — 식신격·편관격·정관 합거 정관격에는 식신견관 줄이 없다."""
    for birth_date, birth_time in (
        ("1964-11-27", "13:30"), ("1955-04-11", "15:30"), ("1975-04-12", "10:30"),
    ):
        ids = {d.pattern_id for d in detect_structure_patterns(_chart(birth_date, birth_time))}
        assert "SIKSIN_GYEONGWAN" not in ids, birth_date


def _rescue_flags(
    r: ManseV2Result, luck: str, geok_name: str | None,
) -> LuckStructureFlags:
    """운 간지 한 건의 구조 배경 판정(운 십성은 파격 십성이 아닌 값으로 고정)."""
    assert r.pillars is not None
    return resolve_luck_structure_flags(
        r.pillars, {}, luck_stem=luck[0], luck_branch=luck[1],
        geok_name=geok_name, luck_ten_gods=("비견", "비견"),
    )


def test_natal_rescue_bound_marks_luck_stem_binding_the_stem_rescuer() -> None:
    """운 庚이 식신을 누르던 편인 乙을 묶으면 '식신견관' 표지 — 감점용 구응 손상과는 별개."""
    r = _chart("1979-12-06", "04:30")
    fl = _rescue_flags(r, "庚辰", "정관격")
    assert fl.natal_rescue_bound == ("식신견관",)
    assert fl.rescue_damaged == ()  # 점수·위험 증폭이 읽는 필드는 건드리지 않는다
    note = next(n for n in fl.notes if n.startswith("원국 구응 묶임"))
    assert "乙(편인)" in note and "운 庚" in note
    assert "寅(정인) 남음" in note  # 지지 본기에 남은 구응을 밝힌다


def test_natal_rescue_bound_counterexamples() -> None:
    """반례 — 약을 묶지 않는 운 / 격 이름 없음 / 약 일부만 묶임 / 병이 지지에만 있음."""
    r = _chart("1979-12-06", "04:30")
    assert _rescue_flags(r, "辛巳", "정관격").natal_rescue_bound == ()  # 辛은 乙을 묶지 않는다
    assert _rescue_flags(r, "庚辰", None).natal_rescue_bound == ()
    # 같은 글자 배치를 편관격 규칙으로 읽으면 관살혼잡의 천간 구응이 己(식신)·乙(편인) 둘이다.
    # 庚은 乙만 묶으므로 표지가 서지 않는다(규칙표 조회가 격 이름을 따르는지도 함께 본다).
    assert {p for _b, _r, p in break_rules_for("편관격")} == {"관살혼잡", "재생살"}
    assert _rescue_flags(r, "庚辰", "편관격").natal_rescue_bound == ()
    # 戊子 戊午 乙巳 壬午 식신격 — 병(편인 癸)은 연지 子 본기에만 있고 천간에는 없다.
    # 운 癸가 천간 구응 戊(정재)를 묶어도 천간 기준 표지는 서지 않는다.
    branch_only = _chart("2008-07-04", "12:30")
    assert branch_only.geokguk is not None and branch_only.geokguk.main_structure == "식신격"
    assert _rescue_flags(branch_only, "癸辰", "식신격").natal_rescue_bound == ()


def test_natal_rescue_bound_adds_reason_code_without_touching_scores(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """엔진: 庚 월운 후보에 근거 코드만 붙고 점수·활성·기여 항목은 그대로다."""
    birth = BirthInput(
        birth_date="1979-12-06", birth_time="04:30", birth_place_name="서울", gender="male",
        reference_date=date(2026, 12, 8),
    )
    chart = calculate(birth)
    months = luck_months(birth, 2026) + luck_months(birth, 2027)
    stems = {m.label: m.stem for m in months}
    monkeypatch.setattr(period_v2_config, "STRUCTURE_BACKGROUND_ENABLED", True)
    original = event_engine_v2.resolve_luck_structure_flags

    def score(with_marker: bool) -> dict[tuple[str, str], EventCandidateV2]:
        def resolver(*args: Any, **kwargs: Any) -> LuckStructureFlags:
            fl = original(*args, **kwargs)
            return fl if with_marker else dataclasses.replace(fl, natal_rescue_bound=())

        monkeypatch.setattr(event_engine_v2, "resolve_luck_structure_flags", resolver)
        c = chart.model_copy(deep=True)
        assert c.luck_cycles is not None
        c.luck_cycles.monthly_luck = months
        cands = EventEngineV2(_DICTS).score(c, levels={GanjiLevel.MONTH})
        return {(x.period, str(x.event_key)): x for x in cands}

    on, off = score(True), score(False)
    assert set(on) == set(off) and on
    code = "格_원국구응묶임_식신견관"
    marked = {k[0] for k, c in on.items() if code in c.reason_codes}
    assert marked and all(stems[p] == "庚" for p in marked)
    assert not any(code in c.reason_codes for c in off.values())
    for k, c in on.items():
        o = off[k]
        assert (c.score, c.raw_score, c.activation, c.contributions) == (
            o.score, o.raw_score, o.activation, o.contributions,
        )


def test_natal_rescue_bound_reason_has_its_own_label() -> None:
    """근거 코드 한글 분류 — '운 파격' 라벨로 뭉개지지 않는다."""
    labels = reason_codes_ko(["格_원국구응묶임_식신견관"])
    assert len(labels) == 1 and labels[0].startswith("원국 구응 묶임")
    assert "길흉 가감 없는 표지" in labels[0]


def test_reason_labels_match_the_longest_prefix() -> None:
    """구응 손상 코드는 제 라벨로 나간다 — 짧은 접두어 `格_운파격` 에 가려지지 않는다."""
    damaged = reason_codes_ko(["格_운파격_구응손상_비겁쟁재"])
    assert damaged == ["운 파격(구응하던 글자가 운 충·합거로 작동 불가)"]
    # 반례: 구응 손상이 아닌 운 파격·경향 코드는 종전 라벨 그대로다.
    assert reason_codes_ko(["格_운파격_비겁쟁재"]) == ["운 파격(격의 상신 손상 — 원국 구응 없음)"]
    assert reason_codes_ko(["格_운파격경향_비겁쟁재"])[0].startswith("운 파격 경향")
    # 어떤 접두어도 더 긴 접두어를 가리지 않는다(표에 항목을 더해도 순서에 기대지 않게).
    table = llm_event_serializer._REASON_PREFIX_KO
    for long_prefix, label in table.items():
        assert reason_codes_ko([long_prefix + "_x"]) == [label], long_prefix
