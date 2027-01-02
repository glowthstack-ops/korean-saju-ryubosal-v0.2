"""합격의 길·면접 날 표·조후 물상 층(2027-01-02).

- 합격의 길: 합격 당락 강의 문답 대조(doc/v2_2/EXTERNAL_TEXT_GAP_PASS_PATH_LECTURE.md). 운 천간이
  이 명식에서 생으로 이어지는지, 원국 천간에 드러난 관성을 극하는지를 서술 블록으로 싣는다.
- 면접 날 표: 같은 규칙을 일진 천간에 적용해 계약일 십성 표 대신 쓴다(계약일 표는 그대로).
- 조후 물상: 원국의 한난·조습 치우침을 대운·세운 글자가 덜어 주는지·더하는지
  (doc/v2_2/FORTUNE_BALANCE_SHADOW.md §8).

반례가 있는 단언만 둔다(LLM 미호출 dry-run).
"""

from __future__ import annotations

from datetime import date

import pytest

from saju_api.services import chat_service, report_service
from saju_api.services.manse_service import calculate
from saju_engines import period_v2_config
from saju_engines.climate_image import (
    CLIMATE_IMAGE_HEADER,
    CLIMATE_IMAGE_RULE,
    MIN_SHIFT,
    ClimateEffect,
    ClimateUnit,
    _unit_line,
    climate_image_block,
    climate_units,
)
from saju_engines.pass_path_lens import (
    INTERVIEW_GRADE_NOTE,
    INTERVIEW_ORDER_DIRECTIVE,
    PASS_PATH_HEADER,
    PASS_PATH_RULE,
    PassPathChart,
    interview_day_fit,
    interview_day_note,
    judge_stem,
    pass_path_block,
    pass_path_chart,
)
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.intent import SubjectKind, SubjectRef
from saju_shared_types.manse_result import ManseV2Result
from saju_shared_types.report import ReportPeriod, ReportSpec

_TODAY = date(2027, 1, 2)


def _birth(day: date, time: str, gender: str) -> BirthInput:
    return BirthInput(
        calendar_type="solar", birth_date=day, birth_time=time, birth_place_name="서울",
        gender=gender, reference_date=_TODAY,
    )


# 庚申 己卯 乙酉 丙戌 — 乙 일간. 천간에 정관 庚·상관 丙이 드러나 있고 인성 천간이 없다.
_WOOD = _birth(date(1980, 3, 13), "20:10", "male")
# 癸亥 戊午 壬辰 癸卯 — 壬 일간. 천간에 편관 戊가 드러나 있고 식상·인성 천간이 없다. 한난·조습
# 축이 서지 않는 명식이다.
_WATER = _birth(date(1983, 7, 3), "07:10", "male")
# 甲子 丙子 癸未 甲寅 — 癸 일간. 차고 습한 쪽으로 축이 선 명식.
_COLD = _birth(date(1984, 12, 15), "04:00", "female")


@pytest.fixture(scope="module")
def wood() -> ManseV2Result:
    return calculate(_WOOD)


@pytest.fixture(scope="module")
def water() -> ManseV2Result:
    return calculate(_WATER)


@pytest.fixture(scope="module")
def cold() -> ManseV2Result:
    return calculate(_COLD)


def _chart(
    *, officer: tuple[str, ...] = (), output: tuple[str, ...] = (), seal: tuple[str, ...] = (),
    counts: dict[str, int] | None = None,
) -> PassPathChart:
    """乙 일간 합성 조건 — 관성 庚辛 · 식상 丙丁 · 재성 戊己 · 인성 壬癸 · 비겁 甲乙."""
    return PassPathChart(
        day_master="乙", officer_stems=officer, output_stems=output, seal_stems=seal,
        counts=counts or {"관성": 1, "비겁": 1, "재성": 1},
    )


# ── 판정(운 천간 하나) ──────────────────────────────────────────────────────────────────
def test_officer_stem_is_favor_unless_exposed_output_breaks_it() -> None:
    """관성 운 천간은 유리 — 원국 천간에 식상이 드러나 있고 인성 천간이 없을 때만 세지 않는다."""
    plain = judge_stem(_chart(), "庚")
    assert plain is not None and (plain.kind, plain.side) == ("officer", "favor")
    broken = judge_stem(_chart(output=("丙(상관)",)), "庚")
    assert broken is not None and (broken.kind, broken.side) == ("officer_broken", "flat")
    assert "丙(상관)" in broken.reason and "막아 줄 인성 천간이 없다" in broken.reason
    # 인성 천간이 있으면 식상이 드러나 있어도 깨지지 않는다.
    guarded = judge_stem(_chart(output=("丙(상관)",), seal=("壬(정인)",)), "庚")
    assert guarded is not None and guarded.kind == "officer"


def test_output_stem_is_caution_only_when_officer_is_exposed_and_unguarded() -> None:
    """식상 운 천간 — 천간에 드러난 관성이 있고 인성 천간이 없을 때만 주의, 그 밖은 줄 없음."""
    quench = judge_stem(_chart(officer=("庚(정관)",)), "丙")
    assert quench is not None and (quench.kind, quench.side) == ("output_quench", "caution")
    # 관성이 지지에만 있는 명식(천간 관성 없음)은 꺼질 것이 없다 — 중립.
    hidden = judge_stem(_chart(counts={"관성": 2, "비겁": 1}), "丙")
    assert hidden is not None and hidden.side == "neutral"
    # 인성 천간이 막아 주면 주의가 아니다.
    guarded = judge_stem(_chart(officer=("庚(정관)",), seal=("癸(편인)",)), "丙")
    assert guarded is not None and guarded.side == "neutral"


@pytest.mark.parametrize(("peers", "kind"), [(3, "peer_output"), (2, "neutral")])
def test_peer_path_needs_no_officer_and_three_peers(peers: int, kind: str) -> None:
    """무관성 + 비겁 3개 이상일 때만 식상 운이 유리(데굴님 "3개이상이어야지 당연히")."""
    verdict = judge_stem(_chart(counts={"관성": 0, "비겁": peers}), "丁")
    assert verdict is not None and verdict.kind == kind
    # 비겁이 많아도 관성 글자가 하나라도 있으면 이 길을 쓰지 않는다.
    with_officer = judge_stem(_chart(counts={"관성": 1, "비겁": 4}), "丁")
    assert with_officer is not None and with_officer.kind == "neutral"


def test_wealth_stem_is_flat_when_wealth_rich_and_officer_weak() -> None:
    """재성 운 — 재성 3개 이상 + 관성 1개 이하이면 유리로 세지 않고 '일이 많은 자리'를 적는다."""
    heavy = judge_stem(_chart(counts={"재성": 3, "관성": 1}), "戊")
    assert heavy is not None and (heavy.kind, heavy.side) == ("wealth_heavy", "flat")
    assert "일이 많은 자리" in heavy.reason
    for counts in ({"재성": 2, "관성": 1}, {"재성": 3, "관성": 2}):
        verdict = judge_stem(_chart(counts=counts), "戊")
        assert verdict is not None and (verdict.kind, verdict.side) == ("wealth", "favor")
    # 관성 글자가 없는 명식에서는 '관성을 생한다'고 적지 않는다.
    no_officer = judge_stem(_chart(counts={"재성": 1, "관성": 0}), "己")
    assert no_officer is not None and "관성을 생한다" not in no_officer.reason


def test_seal_and_peer_stems() -> None:
    """인성 운은 유리(무관성이면 문구가 달라진다), 비겁 운은 줄 없음."""
    seal = judge_stem(_chart(), "壬")
    assert seal is not None and seal.side == "favor" and "관성과 이어진다" in seal.reason
    lone = judge_stem(_chart(counts={"관성": 0}), "壬")
    assert lone is not None and "원국에 관성 글자는 없다" in lone.reason
    peer = judge_stem(_chart(), "甲")
    assert peer is not None and peer.side == "neutral" and interview_day_note(peer) is None
    assert judge_stem(_chart(), "없") is None


def test_interview_day_fit_moves_with_stem_side_and_branch_points() -> None:
    """일진 적합도 — 천간의 쪽(유리 > 중립·세지 않음 > 주의)과 지지 합·충 점수가 함께 움직인다."""
    favor = judge_stem(_chart(), "庚")
    flat = judge_stem(_chart(output=("丙(상관)",)), "庚")
    caution = judge_stem(_chart(officer=("庚(정관)",)), "丙")
    assert interview_day_fit(favor, 0) == 73
    assert interview_day_fit(flat, 0) == interview_day_fit(None, 0) == 50
    assert interview_day_fit(caution, 0) == 27
    low, mid, high = (interview_day_fit(favor, pts) for pts in (-30, 0, 30))
    assert low < mid < high
    assert caution is not None
    assert interview_day_note(caution) == f"면접 관점(주의): {caution.reason}"


# ── 블록 ────────────────────────────────────────────────────────────────────────────────
def test_chart_reads_exposed_stems(wood: ManseV2Result, water: ManseV2Result) -> None:
    chart = pass_path_chart(wood)
    assert chart is not None
    assert (chart.officer_stems, chart.output_stems, chart.seal_stems) == (
        ("庚(정관)",), ("丙(상관)",), (),
    )
    assert chart.officer_unguarded and chart.output_unguarded
    other = pass_path_chart(water)
    assert other is not None and other.officer_stems == ("戊(편관)",) and not other.output_stems


def test_block_lists_non_neutral_years_only(wood: ManseV2Result) -> None:
    """식상 해(丙午·丁未)는 주의, 재성 해(戊申·己酉)는 유리, 비겁 해(甲寅)는 줄이 없다."""
    block = pass_path_block(wood, [(str(y), "") for y in (2026, 2027, 2028, 2034)])
    assert block[0] == PASS_PATH_HEADER and block[-1] == PASS_PATH_RULE
    assert block[1].startswith("원국 천간(일간 乙 제외): 관성 庚(정관) / 식상 丙(상관) / 인성 없음")
    years = [ln for ln in block if ln.startswith("세운 ")]
    assert [ln.split(":")[0] for ln in years] == [
        "세운 2026 丙午 [주의]", "세운 2027 丁未 [주의]", "세운 2028 戊申 [유리]",
    ]
    assert not any("2034" in ln for ln in block)
    # 확정 표현을 싣지 않는다.
    assert "합격·불합격을 확정하지 말 것" in PASS_PATH_RULE
    assert not any("떨어진다" in ln or "불합격한다" in ln for ln in block[1:-1])


def test_block_empty_when_only_neutral_or_too_many_years(wood: ManseV2Result) -> None:
    assert pass_path_block(wood, []) == []
    # 상한(6해)을 넘으면 싣지 않는다.
    assert pass_path_block(wood, [(str(y), "") for y in range(2026, 2033)]) == []
    assert pass_path_block(wood, [(str(y), "") for y in range(2026, 2032)])


# ── 조후 물상 ──────────────────────────────────────────────────────────────────────────
def test_climate_needs_natal_axis(water: ManseV2Result, cold: ManseV2Result) -> None:
    """원국 축이 서지 않은 명식에는 줄이 없다."""
    assert climate_units(water, [2027, 2028]) == ({}, [])
    assert climate_image_block(water, [("2027", "")]) == []
    axes, _units = climate_units(cold, [2027])
    assert axes and all(v < 0 for v in axes.values())


def test_climate_lines_follow_glyph_nature_and_value_shift(cold: ManseV2Result) -> None:
    """찬 명식 — 水 글자 대운은 더하는 줄, 덜어 주는 줄은 값이 가운데로 다가간 기둥에만 선다."""
    _axes, units = climate_units(cold, list(range(2026, 2032)))
    assert units
    for unit in units:
        for eff in unit.effects:
            assert eff.natal_sign == -1
            assert abs(eff.after - eff.before) >= MIN_SHIFT
            warm = any(g in "丙丁巳午未戌" for g in eff.glyphs)
            cool = any(g in "壬癸亥子丑辰" for g in eff.glyphs)
            if eff.relief:
                assert warm and abs(eff.after) < abs(eff.before)
            else:
                assert cool and abs(eff.after) > abs(eff.before)
    block = climate_image_block(cold, [(str(y), "") for y in range(2026, 2032)])
    assert block[0] == CLIMATE_IMAGE_HEADER and block[-1] == CLIMATE_IMAGE_RULE
    assert block[1].startswith("원국: 한난 ")
    assert len(block) == len(units) + 3
    # 상한(6해)을 넘으면 싣지 않는다.
    assert climate_image_block(cold, [(str(y), "") for y in range(2026, 2033)]) == []


def test_climate_tail_depends_on_role_of_the_glyphs() -> None:
    """'풀린다'는 덜어 주는 글자가 모두 용·희신일 때만, 더하는 줄의 '주의'는 용·희신이 없을 때만."""
    relief = ClimateUnit("sewoon", "2027", "丁未", (
        ClimateEffect("temperature", -1, True, -40.0, -28.0, ("丁", "未")),
    ))
    both = _unit_line(relief, {"火": "용신", "土": "희신"})
    assert both.endswith("용·희신 글자라 막혔던 것이 풀린다고 말할 수 있다")
    assert "丁(용신)·未(희신)" in both and "찬 기운을 데워 준다" in both
    mixed = _unit_line(relief, {"火": "용신", "土": "기신"})
    assert mixed.endswith("환경까지만 — 길흉은 용신 줄을 따른다")
    unknown = _unit_line(relief, {})
    assert unknown.endswith("환경까지만 — 길흉은 용신 줄을 따른다")
    add = ClimateUnit("daewoon", "2017~2027", "壬申", (
        ClimateEffect("temperature", -1, False, -40.0, -52.0, ("壬",)),
    ))
    assert _unit_line(add, {"水": "기신"}).endswith("치우침이 더해지는 시기라 주의가 필요하다")
    assert _unit_line(add, {"水": "용신"}).endswith("환경까지만 — 길흉은 용신 줄을 따른다")


def test_climate_block_uses_confirmed_role_map(cold: ManseV2Result) -> None:
    """호출부가 넘긴 역할 매핑(사용자 확정 용신)으로 글자의 역할을 적는다."""
    periods = [(str(y), "") for y in range(2026, 2032)]
    as_yong = climate_image_block(
        cold, periods, favorability={e: "용신" for e in "木火土金水"},
    )
    as_gi = climate_image_block(cold, periods, favorability={e: "기신" for e in "木火土金水"})
    assert as_yong and as_gi and as_yong != as_gi
    assert not any("풀린다고 말할 수 있다" in ln for ln in as_gi[1:-1])
    assert all("(기신)" in ln for ln in as_gi[2:-1])


# ── 채팅 배선 ───────────────────────────────────────────────────────────────────────────
def _preview(birth: BirthInput, question: str) -> str:
    return chat_service.chat(birth, question, today=_TODAY, dry_run=True).prompt_preview or ""


def test_interview_date_pick_uses_interview_table_and_order_directive() -> None:
    """면접 날 고르기 — 표 사유에 면접 적합·면접 관점이 실리고, 답의 순서 지시가 붙는다."""
    prev = _preview(_WOOD, "이번 달에 면접 보기 좋은 날 골라줘")
    assert "[택일 결과 — 면접" in prev
    assert "면접 적합 " in prev and "면접 관점(유리)" in prev
    assert INTERVIEW_GRADE_NOTE[:40] in prev
    assert INTERVIEW_ORDER_DIRECTIVE[:30] in prev
    # 2027년 1월은 입춘 전이라 丙午년에 속한다 — 그 해 줄만 싣는다.
    assert "세운 2026 丙午 [주의]" in prev and "세운 2027 丁未 [" not in prev
    # 일진 천간이 드러난 관성을 극하는 날(丙·丁 날)에는 [추천]이 붙지 않는다.
    rows = [ln for ln in prev.split("\n") if ln.startswith("2027-01-") and "면접 관점(주의)" in ln]
    assert all("[추천]" not in ln for ln in rows)


def test_contract_date_pick_keeps_contract_table() -> None:
    """면접이 아닌 날 고르기(계약일)는 종전 표 그대로 — 면접 사유·지시가 실리지 않는다."""
    prev = _preview(_WOOD, "이번 달에 계약하기 좋은 날 골라줘")
    assert "[택일 결과" in prev
    assert "면접 적합" not in prev and "면접 관점" not in prev
    assert INTERVIEW_ORDER_DIRECTIVE[:30] not in prev


def test_interview_table_flag_off_restores_contract_table(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(period_v2_config, "INTERVIEW_DAY_TABLE_ENABLED", False)
    prev = _preview(_WOOD, "이번 달에 면접 보기 좋은 날 골라줘")
    assert "[택일 결과 — 면접" in prev
    assert "면접 적합" not in prev and INTERVIEW_GRADE_NOTE[:40] not in prev


@pytest.mark.parametrize(("question", "shown"), [
    ("2027년 취업운 어때?", True),
    ("올해 공무원 시험 합격할 수 있을까?", True),
    ("올해 승진할 수 있을까?", False),
    ("2027년 연애운 어때?", False),
])
def test_pass_path_block_only_on_pass_questions(question: str, shown: bool) -> None:
    prev = _preview(_WOOD, question)
    assert (PASS_PATH_HEADER[:20] in prev) is shown
    if shown:
        assert "세운 2027 丁未 [주의]: 丁(식신)이 원국 천간에 드러난 庚(정관)을 극하고" in prev


def test_pass_path_flag_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(period_v2_config, "PASS_PATH_LENS_ENABLED", False)
    assert PASS_PATH_HEADER[:20] not in _preview(_WOOD, "2027년 취업운 어때?")


def test_climate_block_on_period_questions_of_any_domain(monkeypatch: pytest.MonkeyPatch) -> None:
    """조후 물상은 시점이 있는 질문이면 분야와 무관하게 — 축이 서지 않은 명식·플래그 OFF 는 제외."""
    head = CLIMATE_IMAGE_HEADER[:20]
    assert head in _preview(_COLD, "2027년 연애운 어때?")
    assert head in _preview(_COLD, "2027년 취업운 어때?")
    assert head not in _preview(_WATER, "2027년 취업운 어때?")
    assert head not in _preview(_COLD, "내 성격 어때?")
    monkeypatch.setattr(period_v2_config, "CLIMATE_IMAGE_ENABLED", False)
    assert head not in _preview(_COLD, "2027년 연애운 어때?")


# ── 리포트 배선 ─────────────────────────────────────────────────────────────────────────
def _sections(birth: BirthInput, topic: str) -> dict[str, str]:
    spec = ReportSpec(
        product_code="RPT_FOCUS", subjects=[SubjectRef(kind=SubjectKind.SELF, label="본인")],
        topic=topic, period=ReportPeriod(start="2027-01", end="2032-12"),
    )
    return {c.section_id: c.body_prompt for c in report_service.plan_report(birth, spec, _TODAY)}


@pytest.mark.parametrize(("topic", "section"), [("career", "J-06"), ("education", "C-04")])
def test_report_sections_carry_blocks_once(topic: str, section: str) -> None:
    body = _sections(_COLD, topic)[section]
    assert body.count(PASS_PATH_HEADER[:20]) == 1
    assert body.count(CLIMATE_IMAGE_HEADER[:20]) == 1


def test_report_wealth_section_has_climate_but_no_pass_path() -> None:
    """재물 테마 — 조후 물상은 실리고 합격의 길은 실리지 않는다. 축 없는 명식은 조후도 없다."""
    wealth = _sections(_COLD, "wealth")
    assert CLIMATE_IMAGE_HEADER[:20] in wealth["W-06"]
    assert all(PASS_PATH_HEADER[:20] not in body for body in wealth.values())
    no_axis = _sections(_WATER, "career")
    assert all(CLIMATE_IMAGE_HEADER[:20] not in body for body in no_axis.values())


def test_report_flags_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(period_v2_config, "PASS_PATH_LENS_ENABLED", False)
    monkeypatch.setattr(period_v2_config, "CLIMATE_IMAGE_ENABLED", False)
    bodies = _sections(_COLD, "career")
    assert all(PASS_PATH_HEADER[:20] not in b for b in bodies.values())
    assert all(CLIMATE_IMAGE_HEADER[:20] not in b for b in bodies.values())
