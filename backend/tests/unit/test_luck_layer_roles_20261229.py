"""운 풀이 위계 보완 2건 + 구조 배합 흐름의 층 범위 표기 (2026-12-29).

데굴님이 전한 의견(대운은 10년 동안 원국 글자처럼 함께 놓여 합·충·형을 이루고, 세운·월운은 그 판
위의 글자를 건드려 사건을 일으킨다. 월운이 이룬 삼합·방합은 그 달의 일이지 구조 변화가 아니다)을
엔진과 대조한 결과다 — doc/v2_2/EXTERNAL_TEXT_GAP_LUCK_LAYER_ROLES_20261229.md.

1. 대운이 원국과만 이루는 충·형·삼형 완성을 '그 대운 10년의 배경' 블록으로 싣는다.
2. 합·국 블록에 층의 범위 지시(세운·월운·일진이 낀 관계는 그 기간에만 작동)를 싣는다.
3. 구조 배합 흐름 요약에서 세운·월 층의 신규·해소에 범위를 붙인다.
"""

from __future__ import annotations

from datetime import date, time

import pytest

from saju_api.services import chat_service, report_service
from saju_api.services.manse_service import calculate, pattern_timeline
from saju_engines import period_v2_config
from saju_engines.daewoon_natal_relations import (
    DAEWOON_NATAL_RELATION_HEADER,
    DAEWOON_NATAL_RELATION_RULE,
    daewoon_natal_relation_lines,
    daewoon_natal_relations,
)
from saju_engines.luck_hierarchy_render import HIERARCHY_LAYER_SCOPE_RULE
from saju_engines.pattern_transit import daewoon_ganji_by_year
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.manse_result import ManseV2Result

_TODAY = date(2026, 12, 29)
# 壬子 戊申 戊戌 丁巳(남) — 2023~2032 甲寅 대운. 원국 월지 申·시지 巳에 대운 寅이 와서 寅申충과
# 寅巳申 삼형이 완성된다(의견의 예와 같은 꼴).
_TRIPLE = BirthInput(
    birth_date=date(1972, 9, 4), birth_time=time(11, 30), birth_place_name="서울", gender="male",
)
# 庚申 丁亥 己亥 己巳(남) — 壬辰 대운(2027년 관할)은 원국과 충·형이 없다. 癸巳 대운은 월지·일지 亥를
# 함께 충하고 월간 丁과 천간충, 연지 申과 삼형의 두 글자를 이룬다.
_BASE = BirthInput(
    birth_date=date(1980, 11, 22), birth_time=time(9, 40), birth_place_name="서울", gender="male",
)
# 戊辰 丙辰 庚申 己卯(남) — 丙寅 대운은 일지 申과 寅申충(삼형의 두 글자 줄은 충과 겹쳐 싣지 않는다).
_CLASH_ONLY = BirthInput(
    birth_date=date(1988, 5, 5), birth_time=time(6, 10), birth_place_name="서울", gender="male",
)


@pytest.fixture(scope="module")
def triple() -> ManseV2Result:
    return calculate(_TRIPLE)


@pytest.fixture(scope="module")
def base() -> ManseV2Result:
    return calculate(_BASE)


def _preview(birth: BirthInput, question: str) -> str:
    out = chat_service.chat(birth, question, _TODAY, dry_run=True)
    return out.prompt_preview or ""


# ── 1. 대운이 원국과 이루는 충·형 ───────────────────────────────────────────────
def test_daewoon_completes_triple_punishment_and_clash(triple: ManseV2Result) -> None:
    rel = daewoon_natal_relations(triple, "甲寅")
    assert [(r.name, r.who) for r in rel] == [
        ("寅巳申 삼형 완성", "원국 시지 巳 + 원국 월지 申 + 대운 寅"),
        ("寅申충", "원국 월지 申 + 대운 寅"),
    ]
    # 반례 — 충·형이 없는 대운은 빈 목록이다(합·파·해는 이 블록의 범위가 아니다).
    assert daewoon_natal_relations(triple, "壬子") == []
    assert daewoon_natal_relations(triple, "甲") == []


def test_same_relation_on_two_natal_spots_is_one_line(base: ManseV2Result) -> None:
    rel = {r.name: r.who for r in daewoon_natal_relations(base, "癸巳")}
    assert rel["巳亥충"] == "원국 월지 亥 + 원국 일지 亥 + 대운 巳"
    assert rel["丁癸충"] == "원국 월간 丁 + 대운 癸"
    # 삼형의 두 글자 — 대운 글자와 같은 글자인 원국 자리(시지 巳)는 상대가 아니라 싣지 않는다.
    assert rel["巳申 형(삼형의 두 글자)"] == "원국 연지 申 + 대운 巳"


def test_partial_punishment_is_dropped_when_the_pair_is_a_clash() -> None:
    chart = calculate(_CLASH_ONLY)
    assert [r.name for r in daewoon_natal_relations(chart, "丙寅")] == ["寅申충"]


def test_block_lines_follow_labels_and_skip_empty_daewoon(
    triple: ManseV2Result, base: ManseV2Result,
) -> None:
    by_year = daewoon_ganji_by_year(triple)
    lines = daewoon_natal_relation_lines(
        triple, daewoon_by_year=by_year, labels=["2027", "2027-03"],
    )
    assert lines[0].startswith(DAEWOON_NATAL_RELATION_HEADER)
    assert lines[1] == "대운 甲寅:"
    assert lines[2].startswith("- 寅巳申 삼형 완성 [원국 시지 巳 + 원국 월지 申 + 대운 寅]")
    assert lines[3].startswith("- 寅申충 [원국 월지 申 + 대운 寅] · 결: ")
    assert lines[-1] == DAEWOON_NATAL_RELATION_RULE
    assert len(lines) == 5  # 같은 대운은 한 번만
    # 절기월 1월은 앞 해에 속한다 — 2033-01 은 2032년(甲寅 대운)의 달이다.
    assert by_year[2032] == "甲寅" and by_year[2033] != "甲寅"
    jan = daewoon_natal_relation_lines(triple, daewoon_by_year=by_year, labels=["2033-01"])
    assert jan and jan[1] == "대운 甲寅:"
    # 반례 — 실을 관계가 없는 대운이면 블록 자체가 없다(없다는 선언을 싣지 않는다).
    assert daewoon_natal_relation_lines(
        base, daewoon_by_year=daewoon_ganji_by_year(base), labels=["2027"],
    ) == []


def test_chat_period_questions_carry_daewoon_backdrop(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(period_v2_config, "QUESTION_FRAME_SHADOW", False, raising=False)
    for question in ("내년 운세 어때?", "내년 3월 운세 어때?", "요즘 내 대운은 어때?"):
        prompt = _preview(_TRIPLE, question)
        assert prompt.count(DAEWOON_NATAL_RELATION_HEADER) == 1, question
        assert "- 寅巳申 삼형 완성 [원국 시지 巳 + 원국 월지 申 + 대운 寅]" in prompt, question
        assert "- 寅申충 [원국 월지 申 + 대운 寅]" in prompt, question
    # 반례 — 충·형이 없는 대운의 명식, 시점이 없는 원국 질문에는 블록이 없다.
    assert DAEWOON_NATAL_RELATION_HEADER not in _preview(_BASE, "내년 운세 어때?")
    assert DAEWOON_NATAL_RELATION_HEADER not in _preview(_TRIPLE, "내 성격은 어때?")
    monkeypatch.setattr(period_v2_config, "DAEWOON_NATAL_RELATION_BLOCK_ENABLED", False)
    assert DAEWOON_NATAL_RELATION_HEADER not in _preview(_TRIPLE, "내년 운세 어때?")


def _bodies(birth: BirthInput, product: str, topic: str | None) -> dict[str, str]:
    from saju_shared_types.intent import SubjectKind, SubjectRef
    from saju_shared_types.report import ReportPeriod, ReportSpec

    spec = ReportSpec(
        product_code=product,
        subjects=[SubjectRef(kind=SubjectKind.SELF, label="본인")],
        topic=topic, period=ReportPeriod(start="2026-12-01", end="2031-12-31"),
    )
    return {c.section_id: c.body_prompt for c in report_service.plan_report(birth, spec, _TODAY)}


def test_reports_carry_daewoon_backdrop_once_per_section(monkeypatch: pytest.MonkeyPatch) -> None:
    career = _bodies(_TRIPLE, "RPT_FOCUS", "career")
    hit = sorted(sid for sid, body in career.items() if DAEWOON_NATAL_RELATION_HEADER in body)
    assert hit
    assert all(career[sid].count(DAEWOON_NATAL_RELATION_HEADER) == 1 for sid in hit)
    assert all("寅巳申 삼형 완성" in career[sid] for sid in hit)
    # 총운 대운별 페이지 — 그 페이지의 대운 줄만 싣는다.
    full = _bodies(_TRIPLE, "RPT_FULL", None)
    decade = sorted(
        sid for sid, body in full.items()
        if sid.startswith("F-14-D") and DAEWOON_NATAL_RELATION_HEADER in body
    )
    assert decade
    for sid in decade:
        block = full[sid][full[sid].index(DAEWOON_NATAL_RELATION_HEADER):]
        block = block[: block.index("사용 규칙: ①이 관계는")]
        assert block.count("\n대운 ") == 1, sid
    monkeypatch.setattr(period_v2_config, "DAEWOON_NATAL_RELATION_BLOCK_ENABLED", False)
    off = _bodies(_TRIPLE, "RPT_FOCUS", "career")
    assert not any(DAEWOON_NATAL_RELATION_HEADER in body for body in off.values())


# ── 2. 합·국 블록의 층 범위 지시 ────────────────────────────────────────────────
def test_hierarchy_block_states_layer_scope() -> None:
    """합·국·충·형을 싣는 계층 블록의 셋째 줄이 층의 범위 지시다(2026-07-27 일운 스택)."""
    from saju_api.services.chat_service import _DICTS
    from saju_api.services.manse_service import luck_days
    from saju_engines.luck_hierarchy import build_luck_hierarchy
    from saju_engines.luck_hierarchy_render import render_hierarchy_narrative
    from saju_engines.precompute import CompositeBuilder
    from saju_engines.relation_semantics import collect_luck_relation_semantics
    from saju_shared_types.precompute import CompositeLevel

    birth = _BASE.model_copy(update={"reference_date": date(2026, 7, 27)})
    chart = calculate(birth)
    assert chart.luck_cycles is not None
    chart.luck_cycles.daily_luck = luck_days(birth, 2026, 7)
    comps = CompositeBuilder(_DICTS).build(
        chart, "chat", "1.0.0", "2026-07-27T00:00:00+00:00",
        levels={
            CompositeLevel.DAY, CompositeLevel.MONTH, CompositeLevel.YEAR, CompositeLevel.NATAL,
        },
    )
    sems = collect_luck_relation_semantics(
        chart, ["壬", "丙", "乙", "壬"], ["辰", "午", "未", "寅"],
    )
    h = build_luck_hierarchy(
        comps, "day", "2026-07-27", sems, stack_keys={"month": "2026-07", "year": "2026"},
    )
    lines = render_hierarchy_narrative(h)
    assert lines[0].startswith("[상위 운 결합 — 엔진 확정값.")
    assert lines[1].startswith("활성 층위: ")
    assert lines[2] == HIERARCHY_LAYER_SCOPE_RULE
    assert "그 해·그 달·그 날에만 작동한다" in HIERARCHY_LAYER_SCOPE_RULE
    assert "명식의 구조가 바뀐 것처럼 말하지 말 것" in HIERARCHY_LAYER_SCOPE_RULE


# ── 3. 구조 배합 흐름 — 세운·월 층의 상태 이름 ──────────────────────────────────
def test_pattern_timeline_uses_layer_vocabulary() -> None:
    """구조가 '서고 풀린다'는 말은 대운 칸에만, 세운·월 칸의 같은 상태는 발동·차단이다."""
    from saju_engines.pattern_transit import load_pattern_transit_text, status_label_ko

    daewoon_words = {it["label"] for it in load_pattern_transit_text()["items"]}
    for ttype in ("T1", "T2", "T3", "T4", "T5"):
        assert status_label_ko(ttype, "new") in daewoon_words
        assert status_label_ko(ttype, "new", "daewoon") == status_label_ko(ttype, "new")
        for layer in ("year", "month"):
            assert status_label_ko(ttype, "new", layer) == "발동"
            assert status_label_ko(ttype, "resolved", layer) == "차단"
            # 강화·완화는 층에 관계없이 같다(누르고 돕는 것은 세운·월운의 일이다).
            for status in ("strengthened", "weakened", "unchanged"):
                assert status_label_ko(ttype, status, layer) == status_label_ko(ttype, status)
    tl = pattern_timeline(_BASE, 2026)
    month_new = [
        r for r in tl.rows if any(c is not None and c.status == "new" for c in r.months)
    ]
    assert month_new
    for r in month_new:
        assert "월 발동" in r.summary and "월 신규 성립" not in r.summary, r.summary
        assert all(c.label == "발동" for c in r.months if c is not None and c.status == "new")
    # 대운 칸은 종전 낱말 그대로다.
    dw_changed = [
        r for r in tl.rows if r.daewoon is not None and r.daewoon.status in ("new", "resolved")
    ]
    assert dw_changed
    for r in dw_changed:
        assert r.daewoon is not None and r.daewoon.label in daewoon_words
        assert r.daewoon.label not in ("발동", "차단")
    assert "'발동'" in (tl.note or "") and "'차단'" in (tl.note or "")


def test_lower_layer_sentence_does_not_say_structure_is_established(
    triple: ManseV2Result,
) -> None:
    """세운·월운 층 줄은 '새로 성립해요'라고 적지 않는다 — 대운 층 줄만 그 문장을 쓴다."""
    from saju_engines.pattern_transit import (
        LuckGlyph,
        evaluate_pattern_states,
        load_pattern_transit_text,
        pattern_change_lines,
    )
    from saju_engines.structure_patterns import detect_structure_patterns

    natal = detect_structure_patterns(triple)
    stack = [LuckGlyph("daewoon", "甲", "寅"), LuckGlyph("year", "戊", "申")]
    states = evaluate_pattern_states(triple, natal, stack)
    year_new = [s for s in states if s.status_vs_parent == "new" and s.transit_type == "T2"]
    assert year_new, "2028년(甲寅 대운·戊申 세운)에 식신제살이 발동한다"
    lines = pattern_change_lines(states, "year", max_count=10)
    hit = next(ln for ln in lines if year_new[0].name_ko in ln)
    assert hit.startswith(f"[발동] 이 해에 {year_new[0].name_ko} 배합의 조건이 갖춰져 작동해요")
    assert "성립해요" not in hit
    # 반례 — 같은 상태를 대운 층으로 적으면 종전 문장 그대로다.
    as_daewoon = pattern_change_lines(states, "daewoon", max_count=10)
    assert any("배합이 새로 성립해요(기간 한정 작동)" in ln for ln in as_daewoon)
    # 사전 — 덮어쓴 칸은 세운·월운 층에만 쓰인다.
    assert set(load_pattern_transit_text()["lower_layer_text"]) == {"T2"}


def test_role_block_uses_layer_vocabulary(triple: ManseV2Result) -> None:
    """'원국 구조 × 운' 줄 — 대운 줄은 '새로 섬', 세운·월운 줄은 '발동'."""
    from saju_engines.luck_structure_tags import natal_luck_role_lines
    from saju_engines.structure_patterns import detect_structure_patterns

    assert triple.luck_cycles is not None
    sewoon = {
        int(p.label[:4]): p.ganji
        for d in triple.luck_cycles.daewoon_table for p in (d.sewoon or [])
        if p.label[:4].isdigit()
    }
    years = [str(y) for y in range(2027, 2033)]
    lines = natal_luck_role_lines(
        triple, detect_structure_patterns(triple),
        daewoon_by_year=daewoon_ganji_by_year(triple), sewoon_by_year=sewoon,
        month_ganji={}, labels=years,
    )
    dw = [ln for ln in lines if ln.startswith("대운 ")]
    sw = [ln for ln in lines if ln.startswith("세운 ")]
    assert dw and sw
    assert any("새로 섬" in ln for ln in dw)
    assert not any("새로 섬" in ln or "풀림" in ln for ln in sw)
    assert not any("발동" in ln or "차단" in ln for ln in dw)


# ── 4. 운 층 사이의 천간 극(문헌 정리 — LUCK_LAYER_LITERATURE_20261229.md §3-2) ──────────
def _sewoon(result: ManseV2Result) -> dict[int, str]:
    assert result.luck_cycles is not None
    return {
        int(p.label[:4]): p.ganji
        for d in result.luck_cycles.daewoon_table for p in (d.sewoon or [])
        if p.label[:4].isdigit()
    }


def _control_lines(
    result: ManseV2Result, labels: list[str], *,
    daewoon: dict[int, str] | None = None, sewoon: dict[int, str] | None = None,
    months: dict[str, str] | None = None, max_years: int | None = None,
) -> list[str]:
    from saju_engines.luck_layer_stem_control import luck_layer_stem_control_lines
    from saju_engines.structure_patterns import detect_structure_patterns

    return luck_layer_stem_control_lines(
        result, detect_structure_patterns(result),
        daewoon_by_year=daewoon if daewoon is not None else daewoon_ganji_by_year(result),
        sewoon_by_year=sewoon if sewoon is not None else _sewoon(result),
        month_ganji=months or {}, labels=labels, max_years=max_years,
    )


def test_stem_control_direction_follows_role_of_struck_glyph(base: ManseV2Result) -> None:
    """극을 받는 글자의 역할로 방향 문장이 갈린다 — 壬辰 대운(壬 = 구신) × 2026~2029 세운."""
    from saju_engines.luck_layer_stem_control import (
        LUCK_LAYER_STEM_CONTROL_HEADER,
        LUCK_LAYER_STEM_CONTROL_RULE,
    )

    lines = _control_lines(base, ["2026", "2027", "2028", "2029"])
    assert lines[0].startswith(LUCK_LAYER_STEM_CONTROL_HEADER)
    assert lines[-1] == LUCK_LAYER_STEM_CONTROL_RULE
    body = lines[1:-1]
    # 대운이 세운을 극함 — 극을 받는 丙(희신)이 제 지지 午에 뿌리를 둬 '눌린다'는 방향을 붙이지
    # 않는다(2027-01-01. 종전에는 "그 해의 도움이 덜 실리는 쪽일 수 있다").
    assert (
        "세운 丙午 2026년 ↔ 대운 壬辰: 대운 천간 壬(구신)이 세운 천간 丙(희신)을 극한다 — "
        "다만 丙은 제 지지 午에 뿌리를 둔 글자라 이 극에 쉽게 눌리지 않는다"
        "(그 도움이 줄었다고 보지 않는다)."
    ) in body
    # 세운이 대운을 극함 — 대운의 부담 글자(壬 구신)가 눌린다.
    assert (
        "세운 戊申 2028년 ↔ 대운 壬辰: 세운 천간 戊(용신)이 대운 천간 壬(구신)을 극한다 — "
        "대운의 부담 글자가 눌려, 대운의 부담이 그 해에는 덜 드러나는 쪽일 수 있다."
    ) in body
    # 반례 — 丁壬은 천간합이라 극 줄을 만들지 않는다(합은 운끼리의 합 블록이 맡는다).
    assert not any(ln.startswith("세운 丁未 2027년") for ln in body)
    assert len(body) == 3
    # 방향 문장은 가능성형으로만 끝난다(뿌리를 둔 글자의 줄은 방향 문장이 없다).
    assert all(ln.endswith("쪽일 수 있다.") for ln in body if "쉽게 눌리지 않는다" not in ln)
    assert sum("쉽게 눌리지 않는다" in ln for ln in body) == 1


def test_stem_control_neutral_role_states_fact_only(triple: ManseV2Result) -> None:
    """극을 받는 글자가 한신이면 관계 사실만 적는다. 천간 극과 지지 충이 겹친 해는 그 사실도."""
    body = _control_lines(triple, ["2028", "2029", "2030"])[1:-1]
    assert "세운 庚戌 2030년 ↔ 대운 甲寅: 세운 천간 庚(용신)이 대운 천간 甲(한신)을 극한다." in body
    clash = next(ln for ln in body if ln.startswith("세운 戊申 2028년"))
    assert "대운 천간 甲(한신)이 세운 천간 戊(구신)을 극한다" in clash
    assert "지지 寅·申도 충이라 천간과 지지가 함께 부딪히는 해다 — 변동이 큰 쪽일 수 있다" in clash
    # 반례 — 甲己는 천간합이라 2029년 줄이 없다.
    assert not any(ln.startswith("세운 己酉 2029년") for ln in body)


def test_stem_control_same_ganji_year_and_month_lines(base: ManseV2Result) -> None:
    """대운과 세운의 간지가 같은 해 줄, 월운과 세운·대운 사이 줄."""
    same = _control_lines(base, ["2028"], daewoon={2028: "戊申"}, sewoon={2028: "戊申"})[1:-1]
    assert same == [
        "세운 戊申 2028년 ↔ 대운 戊申: 대운과 세운의 간지가 같다(戊申) — 그 글자의 작용이 그 해에 "
        "겹쳐 커진다(천간 戊 = 용신). 도움 글자면 도움이, 부담 글자면 부담이 커지는 쪽일 수 있다."
    ]
    # 절기월 1월은 앞 해의 세운·대운을 본다.
    months = _control_lines(
        base, ["2027-03", "2027-06", "2028-01"],
        months={"2027-03": "癸卯", "2027-06": "丙午", "2028-01": "癸丑"},
    )[1:-1]
    assert (
        "월운 2027-03 癸卯 ↔ 세운 丁未: 월운 천간 癸(구신)이 세운 천간 丁(희신)을 극한다 — "
        "세운의 도움 글자가 눌려, 세운의 도움이 그 달에는 덜 실리는 쪽일 수 있다."
    ) in months
    assert (
        "월운 2027-06 丙午 ↔ 대운 壬辰: 대운 천간 壬(구신)이 월운 천간 丙(희신)을 극한다 — "
        "다만 丙은 제 지지 午에 뿌리를 둔 글자라 이 극에 쉽게 눌리지 않는다"
        "(그 도움이 줄었다고 보지 않는다)."
    ) in months
    assert any(ln.startswith("월운 2028-01 癸丑 ↔ 세운 丁未:") for ln in months)
    # 반례 — 丙午월과 丁未 세운은 같은 오행이라 줄이 없다.
    assert not any(ln.startswith("월운 2027-06 丙午 ↔ 세운") for ln in months)


def test_stem_control_caps_and_incomplete_chart(base: ManseV2Result) -> None:
    """세운 줄은 해 수가 상한을 넘으면 통째로 빠지고, 대운별 페이지 상한(10해)에서는 실린다."""
    from saju_engines.luck_structure_tags import ROLE_BLOCK_DECADE_YEARS, ROLE_BLOCK_MAX_YEARS

    years = [str(y) for y in range(2026, 2026 + ROLE_BLOCK_MAX_YEARS + 1)]
    assert _control_lines(base, years) == []
    assert _control_lines(base, years, max_years=ROLE_BLOCK_DECADE_YEARS)
    # 극이 없는 해만 물으면 블록이 없다(丁壬 합).
    assert _control_lines(base, ["2027"]) == []
    # 시주 미상 — 역할을 확정하지 않으므로 싣지 않는다.
    unknown = calculate(BirthInput(
        birth_date=date(1980, 11, 22), birth_time=None, birth_place_name="서울", gender="male",
    ))
    assert _control_lines(unknown, ["2026", "2028"]) == []


def test_stem_control_sentence_particles() -> None:
    """역할 표기가 없을 때 조사는 천간의 읽기를 따른다(무·기·계는 받침 없음)."""
    from saju_engines.luck_layer_stem_control import LayerStemControl

    rel = LayerStemControl(
        upper_layer="daewoon", lower_layer="year", upper_stem="壬", lower_stem="戊",
        upper_role="", lower_role="", lower_controls_upper=True,
    )
    assert rel.sentence == "세운 천간 戊가 대운 천간 壬을 극한다."
    rel = LayerStemControl(
        upper_layer="year", lower_layer="month", upper_stem="甲", lower_stem="己",
        upper_role="", lower_role="", lower_controls_upper=False,
    )
    assert rel.sentence == "세운 천간 甲이 월운 천간 己를 극한다."


def test_stem_control_rooted_struck_glyph_has_no_direction(base: ManseV2Result) -> None:
    """극을 받는 천간이 제 지지에 뿌리를 두면 '눌린다'는 방향 문장을 붙이지 않는다(2027-01-01).

    뿌리 = 그 기둥의 지지 본기가 천간과 같은 오행(丙午·戊戌·庚申). 辰·丑 위의 壬·庚처럼 본기가 다른
    기둥은 뿌리로 세지 않는다. 역할이 한신이면 뿌리가 있어도 사실만 적는다.
    """
    from saju_engines.luck_layer_stem_control import LayerStemControl, stem_control
    from saju_engines.luck_structure_tags import natal_structure_profile
    from saju_engines.structure_patterns import detect_structure_patterns

    profile = natal_structure_profile(base, detect_structure_patterns(base))
    assert profile is not None
    rooted = stem_control(profile, ("year", "丙午"), ("month", "壬辰"))
    assert rooted is not None and rooted.struck_stem == "丙" and rooted.struck_root == "午"
    assert rooted.sentence.endswith(
        "다만 丙은 제 지지 午에 뿌리를 둔 글자라 이 극에 쉽게 눌리지 않는다"
        "(그 도움이 줄었다고 보지 않는다)."
    )
    # 반례 — 같은 두 천간이라도 극을 받는 쪽이 뿌리 없는 기둥이면 종전 방향 문장이다.
    bare = stem_control(profile, ("year", "丙申"), ("month", "壬辰"))
    assert bare is not None and bare.struck_root == ""
    assert bare.sentence.endswith("세운의 도움이 그 달에는 덜 실리는 쪽일 수 있다.")
    # 반례 — 극하는 쪽의 뿌리는 보지 않는다(壬子가 丙申을 극).
    striker_rooted = stem_control(profile, ("year", "丙申"), ("month", "壬子"))
    assert striker_rooted is not None and striker_rooted.struck_root == ""
    # 부담 글자·받침 없는 천간의 조사, 역할 없는 글자.
    rel = LayerStemControl(
        upper_layer="daewoon", lower_layer="year", upper_stem="戊", lower_stem="甲",
        upper_role="기신", lower_role="용신", lower_controls_upper=True, struck_root="戌",
    )
    assert rel.sentence == (
        "세운 천간 甲(용신)이 대운 천간 戊(기신)을 극한다 — 다만 戊는 제 지지 戌에 뿌리를 둔 "
        "글자라 이 극에 쉽게 눌리지 않는다(그 부담이 줄었다고 보지 않는다)."
    )
    neutral = LayerStemControl(
        upper_layer="daewoon", lower_layer="year", upper_stem="戊", lower_stem="甲",
        upper_role="한신", lower_role="용신", lower_controls_upper=True, struck_root="戌",
    )
    assert neutral.sentence == "세운 천간 甲(용신)이 대운 천간 戊(한신)을 극한다."


def test_chat_and_reports_carry_stem_control_block(monkeypatch: pytest.MonkeyPatch) -> None:
    from saju_engines.luck_layer_stem_control import LUCK_LAYER_STEM_CONTROL_HEADER as HEADER

    monkeypatch.setattr(period_v2_config, "QUESTION_FRAME_SHADOW", False, raising=False)
    prompt = _preview(_BASE, "2028년 운세 어때?")
    assert prompt.count(HEADER) == 1
    assert (
        "세운 戊申 2028년 ↔ 대운 壬辰: 세운 천간 戊(용신)이 대운 천간 壬(구신)을 극한다" in prompt
    )
    # 반례 — 극이 없는 해(丁壬 합), 시점이 없는 원국 질문에는 블록이 없다.
    assert HEADER not in _preview(_BASE, "내년 운세 어때?")
    assert HEADER not in _preview(_BASE, "내 성격은 어때?")
    # 리포트 — 기간 섹션에 섹션당 한 번, 대운별 페이지에는 그 대운의 해만.
    career = _bodies(_BASE, "RPT_FOCUS", "career")
    hit = sorted(sid for sid, body in career.items() if HEADER in body)
    assert hit
    assert all(career[sid].count(HEADER) == 1 for sid in hit)
    full = _bodies(_BASE, "RPT_FULL", None)
    decade = sorted(
        sid for sid, body in full.items() if sid.startswith("F-14-D") and HEADER in body
    )
    assert decade
    for sid in decade:
        block = full[sid][full[sid].index(HEADER):]
        block = block[: block.index("사용 규칙: ①방향 문장은")]
        year_lines = [ln for ln in block.splitlines()[1:] if "↔ 대운 " in ln]
        assert len({ln.split("↔ 대운 ")[1][:2] for ln in year_lines}) == 1, sid
    monkeypatch.setattr(period_v2_config, "LUCK_LAYER_STEM_CONTROL_BLOCK_ENABLED", False)
    assert HEADER not in _preview(_BASE, "2028년 운세 어때?")
    assert not any(HEADER in body for body in _bodies(_BASE, "RPT_FOCUS", "career").values())
