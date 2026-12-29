"""결혼 결정 안정 창(2026-12-29) — 운의 지지가 일지(배우자 자리)를 충하는 세운 해·대운 기간.

결혼운 강의 대조: 결혼 결정은 일지가 흔들리지 않는 때에 굳히는 쪽이 낫다. 엔진이 이 명식의 일지를
충하는 글자와 세운 충 해·충 대운을 계산해 싣는다. 대운 충은 10년 배경으로만 알리고 '서두르지 말라'
는 권고는 세운 충 해에만 붙인다(데굴님 결정). 서술 전용 — 사건 점수·선별은 그대로다.

반례가 있는 단언만 둔다.
"""

from __future__ import annotations

import copy
import json
from datetime import date, time
from pathlib import Path

import pytest

from saju_api.services import chat_service, report_service
from saju_api.services.manse_service import calculate
from saju_api.services.report_service import (
    _expand_report_plans,
    _ReportData,
    build_section_context,
)
from saju_engines import marriage_decision_window as W
from saju_engines import period_v2_config
from saju_engines.dictionaries import (
    MARRIAGE_DECISION_TEXT_IDS,
    MarriageDecisionTextFile,
    _lint_marriage_decision_text,
)
from saju_engines.report_plan import build_section_plans
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.intent import InlineBirth, SubjectKind, SubjectRef
from saju_shared_types.manse_result import ManseV2Result
from saju_shared_types.report import ReportPeriod, ReportSpec

_DICT = (
    Path(__file__).resolve().parents[2]
    / "dictionaries" / "interpretations" / "marriage_decision_text.json"
)
_TODAY = date(2026, 12, 29)
_YEARS = range(2026, 2032)
_HEAD = "[결혼 결정 안정 창 — 엔진 판정(서술 전용, 사건 점수 불변)]"
_PAIR_HEAD = "[두 사람의 결혼 결정 안정 창 — 엔진 판정(서술 전용)]"
_TAG = "이 대운의 지지가 일지(배우자 자리)를 충한다"
_REASON = "배우자 자리(일지) 충 해(2027년 丁未)"
_BIG = "[큰 결정 타이밍"

# 壬申 癸卯 己丑 辛未(여) — 일지 丑, 충하는 글자 未. 2027년 丁未가 세운 충 해이고 2026~2031에
# 지지가 未인 대운은 없다(己亥 대운).
_S = BirthInput(
    birth_date=date(1992, 3, 14), birth_time=time(14, 20), birth_place_name="서울", gender="female",
)
# 戊辰 甲寅 甲辰 己巳(여) — 일지 辰, 충하는 글자 戌. 庚戌 대운(2023~2032)이 일지를 충하고 그 안의
# 2030년 庚戌이 세운 충 해다(겹침). 庚은 편관이라 이 대운에 배우자성 대운 라벨이 붙는다.
_O = BirthInput(
    birth_date=date(1988, 2, 19), birth_time=time(10, 30), birth_place_name="서울", gender="female",
)
# 庚午 癸未 己亥 戊辰(남) — 일지 亥, 충하는 글자 巳. 2026~2031에 巳 세운·巳 대운이 없다(다음 세운
# 충 해 2037년 丁巳).
_N = BirthInput(
    birth_date=date(1990, 8, 2), birth_time=time(7, 10), birth_place_name="서울", gender="male",
)


def _raw() -> dict:
    data: dict = json.loads(_DICT.read_text("utf-8"))
    return data


@pytest.fixture(scope="module")
def chart_s() -> ManseV2Result:
    return calculate(_S)


@pytest.fixture(scope="module")
def chart_o() -> ManseV2Result:
    return calculate(_O)


@pytest.fixture(scope="module")
def chart_n() -> ManseV2Result:
    return calculate(_N)


# ── 사전 ──────────────────────────────────────────────────────────────────────


def test_dictionary_passes_lint_and_ids_match_engine() -> None:
    file = MarriageDecisionTextFile.model_validate(_raw())
    assert _lint_marriage_decision_text(file) == []
    assert sorted(it.id for it in file.items) == sorted(W.MARRIAGE_DECISION_TEXT_IDS)
    assert MARRIAGE_DECISION_TEXT_IDS == W.MARRIAGE_DECISION_TEXT_IDS


@pytest.mark.parametrize(
    ("item_id", "field", "value", "needle"),
    [
        # 결과를 확정하거나 금지하는 말은 싣지 않는다(권유로만).
        ("grade_sewoon", "text", "{years} = 이 해에 한 결혼은 깨진다고 본다.", "'깨진다'"),
        ("advice_rush", "text", "불안정한 시기에는 결혼을 절대 서두르면 안 된다고 본다.", "'절대'"),
        # 자리표가 빠지면 해·기간이 실리지 않는다.
        ("grade_sewoon", "text", "세운이 일지를 충하는 해에는 굳히는 결정을 넘겨 정할 수 있다.",
         "자리표 {years}"),
        ("header", "id", "headline", "21종을 한 번씩"),
    ],
)
def test_lint_rejects_verdict_words_missing_slots_and_unknown_ids(
    item_id: str, field: str, value: str, needle: str,
) -> None:
    raw = copy.deepcopy(_raw())
    next(it for it in raw["items"] if it["id"] == item_id)[field] = value
    errors = _lint_marriage_decision_text(MarriageDecisionTextFile.model_validate(raw))
    assert any(needle in e for e in errors), errors


# ── 판정 ──────────────────────────────────────────────────────────────────────


def test_clash_of_covers_the_six_pairs() -> None:
    pairs = {"子": "午", "丑": "未", "寅": "申", "卯": "酉", "辰": "戌", "巳": "亥"}
    for a, b in pairs.items():
        assert W.clash_of(a) == b and W.clash_of(b) == a
    assert W.clash_of("甲") is None


def test_window_separates_sewoon_years_from_daewoon_backdrop(
    chart_s: ManseV2Result, chart_o: ManseV2Result, chart_n: ManseV2Result,
) -> None:
    s = W.decision_window(chart_s, _YEARS)
    assert s is not None and (s.day_branch, s.clash_branch) == ("丑", "未")
    assert [c.label for c in s.sewoon] == ["2027년 丁未"] and s.daewoon == ()
    assert s.overlap == () and [c.year for c in s.sewoon_only] == [2027]
    o = W.decision_window(chart_o, _YEARS)
    assert o is not None and (o.day_branch, o.clash_branch) == ("辰", "戌")
    assert [d.label for d in o.daewoon] == ["2023~2032 庚戌"]
    assert [c.label for c in o.overlap] == ["2030년 庚戌"] and o.sewoon_only == ()
    assert o.daewoon_years == frozenset(_YEARS)
    n = W.decision_window(chart_n, _YEARS)
    assert n is not None and n.sewoon == () and n.daewoon == () and n.next_year == 2037
    # 본 해 밖의 충 해는 세지 않는다.
    assert W.decision_window(chart_s, [2026, 2028]).sewoon == ()  # type: ignore[union-attr]
    assert W.decision_window(chart_s, []) is None


def test_unconfirmed_day_pillar_is_not_judged(chart_s: ManseV2Result) -> None:
    hu = chart_s.hour_unknown
    if hu is None:
        from saju_shared_types.manse_result import HourUnknownAnalysis

        hu = HourUnknownAnalysis.model_construct(unconfirmed=["day_master"])
    else:
        hu = hu.model_copy(update={"unconfirmed": ["day_master"]})
    unsure = chart_s.model_copy(update={"hour_unknown": hu})
    assert W.decision_window(unsure, _YEARS) is None
    assert W.decision_window_block(unsure, _YEARS) == []
    assert W.clash_reason(unsure, [2027]) is None
    assert W.daewoon_clash_tag(unsure, "乙未") == ""


def test_block_advises_only_for_sewoon_years(
    chart_s: ManseV2Result, chart_o: ManseV2Result, chart_n: ManseV2Result,
) -> None:
    s = W.decision_window_block(chart_s, _YEARS, cand_years=[2027, 2028])
    assert s[0].startswith(_HEAD) and "일지(배우자 자리) = 丑 · 일지를 충하는 글자 = 未" in s[0]
    assert s[1].startswith("- 충의 결: 土 충(辰戌·丑未)")
    assert "- 본 기간: 2026~2031년(세운은 입춘 기준)" in s
    assert any(ln.startswith("- 2027년 丁未 = 세운이 일지를 충하는 해다.") for ln in s)
    assert any("후보 목록의 결혼·인연 신호 가운데 2027년 丁未 후보" in ln for ln in s)
    assert any(ln.startswith("- 함께 전할 말") for ln in s)
    assert not any("대운의 지지가 일지를 충한다" in ln for ln in s)
    # 후보 해가 충 해와 겹치지 않으면 대조 줄이 없다.
    no_hit = W.decision_window_block(chart_s, _YEARS, cand_years=[2028])
    assert not any("후보 목록" in ln for ln in no_hit)
    # 겹침 해 + 대운 배경 — 배경 줄은 세운 충이 없는 해를 굳힐 해로 적는다.
    o = W.decision_window_block(chart_o, _YEARS)
    assert any(ln.startswith("- 2030년 庚戌 = 대운과 세운이 함께 일지를 충하는 해다") for ln in o)
    backdrop = [ln for ln in o if "2023~2032 庚戌 대운의 지지가 일지를 충한다" in ln]
    assert len(backdrop) == 1 and "2026·2027·2028·2029·2031년" in backdrop[0]
    assert "배경만으로 결혼을 미루라고 권하지 말 것" in backdrop[0]
    # 충이 없으면 미룰 근거가 없다는 줄만 — 함께 전할 말도 없다.
    n = W.decision_window_block(chart_n, _YEARS)
    assert any("일지를 충하는 대운·세운이 없다" in ln and "2037년" in ln for ln in n)
    assert not any(ln.startswith("- 함께 전할 말") for ln in n)
    # 배우자 덕을 물었을 때만 그 문구가 붙는다.
    assert any("배우자 덕은" in ln for ln in W.decision_window_block(chart_n, _YEARS, virtue=True))
    assert not any("배우자 덕은" in ln for ln in s)


def test_pair_line_adds_struck_phrase_only_when_luck_controls_day_branch() -> None:
    def line(day: str, clash: str) -> str:
        win = W.DecisionWindow(
            day_branch=day, clash_branch=clash, years=(2026,), sewoon=(), daewoon=(),
            daewoon_years=frozenset(), next_year=2030,
        )
        return W._pair_line(win, W._texts())

    struck = "운의 水 기운이 일지의 火 기운을 치는 방향"
    assert "水火 충" in line("午", "子") and struck in line("午", "子")  # 水가 火를 극
    assert "치는 방향" not in line("子", "午")  # 반대 방향 — 운이 일지를 극하지 않는다
    assert "운의 金 기운이 일지의 木 기운을 치는 방향" in line("卯", "酉")
    assert "치는 방향" not in line("酉", "卯")
    assert "치는 방향" not in line("丑", "未")  # 土끼리는 극이 아니다


# ── 질문 표지·해 범위 ───────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "question",
    [
        "내년에 결혼해도 될까?", "결혼 날짜 잡아도 될까?", "언제 결혼할 수 있을까?",
        "남자친구랑 상견례 해도 될까?", "재혼 언제쯤 가능할까?", "올해 식 올려도 돼?",
        "결혼했으면 좋겠는데 언제가 좋아?", "결혼한다면 언제가 좋을까?",
        "이번에 살림 합쳐도 될까?",
    ],
)
def test_marriage_decision_question_markers(question: str) -> None:
    assert W.is_marriage_decision_question(question)


@pytest.mark.parametrize(
    "question",
    [
        "언제 연애할 수 있을까?", "올해 연애운 어때?",
        # 이미 결혼한 사람의 질문 — 부부 맥락 블록이 맡는다.
        "결혼 생활이 너무 힘들어", "결혼한 지 3년 됐는데 요즘 자주 싸워", "이혼해야 할까?",
        "2019년에 결혼했는데 왜 이렇게 힘들까", "결혼 후에 일이 잘 풀릴까?", "파혼할까 고민돼",
        # '식 올려'가 다른 낱말의 끝에 걸리지 않는다.
        "제사상에 음식 올려도 돼?",
    ],
)
def test_marriage_decision_question_rejects_love_and_married_questions(question: str) -> None:
    assert not W.is_marriage_decision_question(question)


def test_spouse_virtue_marker_and_decision_years() -> None:
    assert W.asks_spouse_virtue("나 배우자 덕 있어?") and W.asks_spouse_virtue("남편복 있을까")
    assert not W.asks_spouse_virtue("결혼 언제 해?")
    assert W.decision_years(2026) == [2026, 2027, 2028, 2029, 2030, 2031]
    # 질문·후보가 더 먼 해를 가리키면 사이를 비우지 않고 거기까지, 12해를 넘기지 않는다.
    assert W.decision_years(2026, [2033]) == list(range(2026, 2034))
    assert W.decision_years(2026, None, [2045]) == list(range(2026, 2038))
    assert W.decision_years(2026, [2024]) == list(range(2026, 2032))  # 지난 해는 보지 않는다


def test_clash_reason_uses_sewoon_years_only(
    chart_s: ManseV2Result, chart_o: ManseV2Result,
) -> None:
    assert _REASON in (W.clash_reason(chart_s, [2026, 2027]) or "")
    assert W.clash_reason(chart_s, [2028]) is None
    # 대운 충만 걸친 해는 근거로 올리지 않는다(10년 배경).
    assert W.clash_reason(chart_o, [2026, 2027]) is None
    assert "2030년 庚戌" in (W.clash_reason(chart_o, [2030]) or "")
    assert W.has_sewoon_clash(chart_s, [2027]) and not W.has_sewoon_clash(chart_o, [2027])


def test_pair_block_reads_one_sided_and_shared_years(
    chart_s: ManseV2Result, chart_n: ManseV2Result,
) -> None:
    one = W.pair_decision_window_block(chart_s, chart_n, _YEARS, "본인", "남친")
    assert one[0].startswith(_PAIR_HEAD)
    assert one[1].startswith("- 본인: 일지 丑 ← 충하는 글자 未 · 세운 충 해 2027년 丁未")
    assert one[2].startswith("- 남친: 일지 亥 ← 충하는 글자 巳 · 세운 충 해 없음")
    assert any(ln.startswith("- 2027년(본인) — 한 사람만") for ln in one)
    both = W.pair_decision_window_block(chart_s, chart_s, _YEARS)
    assert any(ln.startswith("- 2027년 — ") for ln in both)
    assert not any("한 사람만" in ln for ln in both)
    none = W.pair_decision_window_block(chart_n, chart_n, _YEARS)
    assert not any("한 사람만" in ln or ln.startswith("- 2027년") for ln in none)
    assert len(none) == 5  # 머리말·두 사람·없음 줄·사용 규칙


def test_daewoon_tag_only_for_the_clashing_branch(chart_o: ManseV2Result) -> None:
    assert _TAG in W.daewoon_clash_tag(chart_o, "庚戌")
    assert W.daewoon_clash_tag(chart_o, "庚申") == ""
    assert _TAG in W.daewoon_clash_tag_for("辰", "庚戌")
    assert W.daewoon_clash_tag_for(None, "庚戌") == "" and W.daewoon_clash_tag_for("", "庚戌") == ""


# ── 채팅 배선 ──────────────────────────────────────────────────────────────────


def _preview(birth: BirthInput, question: str, **kwargs: object) -> str:
    resp = chat_service.chat(birth, question, _TODAY, dry_run=True, **kwargs)  # type: ignore[arg-type]
    return resp.prompt_preview or ""


def test_chat_carries_block_and_feeds_big_decision_directive(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ask = "내년에 결혼해도 될까?"
    hit = _preview(_S, ask)
    assert hit.count(_HEAD) == 1 and "2027년 丁未 = 세운이 일지를 충하는 해다" in hit
    assert _BIG in hit and _REASON in hit  # 충 해가 큰 결정 지시문의 불리 근거로 들어간다
    # '결혼 날짜 잡아도 될까'도 큰 결정으로 잡힌다(시점이 없으면 올해와 내년을 본다).
    date_q = _preview(_S, "결혼 날짜 잡아도 될까?")
    assert _HEAD in date_q and _BIG in date_q and _REASON in date_q
    # 충이 없는 명식 — 블록은 실리되 근거가 올라가지 않는다.
    calm = _preview(_N, ask)
    assert _HEAD in calm and "일지를 충하는 대운·세운이 없다" in calm
    assert "배우자 자리(일지) 충 해" not in calm
    # 반례 — 결혼을 묻지 않은 연애 질문, 이혼 질문, 기혼 프로필에는 블록이 없다.
    assert _HEAD not in _preview(_S, "언제 연애할 수 있을까?")
    assert _HEAD not in _preview(_S, "이혼해야 할까?")
    assert _HEAD not in _preview(_S, ask, relationship_status="married")
    # 끄면 블록도 근거도 실리지 않는다.
    monkeypatch.setattr(period_v2_config, "MARRIAGE_DECISION_WINDOW_ENABLED", False)
    off = _preview(_S, ask)
    assert _HEAD not in off and _REASON not in off


def test_chat_pair_block_only_for_romantic_partner_and_marriage_question() -> None:
    ask = "남자친구랑 내년에 결혼해도 될까?"
    pair = _preview(_S, ask, partner_birth=_N, partner_label="남친")
    assert pair.count(_PAIR_HEAD) == 1 and "- 2027년(본인) — 한 사람만" in pair
    # 반례 — 결혼을 묻지 않은 궁합 질문에는 두 사람 블록이 없다.
    plain = _preview(_S, "남자친구랑 궁합 어때?", partner_birth=_N, partner_label="남친")
    assert _PAIR_HEAD not in plain


def test_chat_daewoon_table_carries_clash_tag_unless_married() -> None:
    ask = "내년에 결혼해도 될까?"
    assert _TAG in _preview(_O, ask)
    assert _TAG not in _preview(_O, ask, relationship_status="married")
    assert _TAG not in _preview(_N, ask)  # 충하는 대운이 없다


# ── 리포트 배선 ────────────────────────────────────────────────────────────────


def _spec(product: str, topic: str | None, start: str, end: str) -> ReportSpec:
    return ReportSpec(
        product_code=product,  # type: ignore[arg-type]
        subjects=[SubjectRef(kind=SubjectKind.SELF, label="본인")],
        topic=topic, period=ReportPeriod(start=start, end=end),
    )


def _bodies(
    birth: BirthInput, product: str, topic: str | None,
    start: str = "2026-12-01", end: str = "2031-12-31",
) -> dict[str, str]:
    spec = _spec(product, topic, start, end)
    return {c.section_id: c.body_prompt for c in report_service.plan_report(birth, spec, _TODAY)}


def _sections(bodies: dict[str, str], needle: str) -> list[str]:
    return sorted(sid for sid, body in bodies.items() if needle in body)


def test_relationship_report_carries_block_in_period_sections(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    love = _bodies(_S, "RPT_FOCUS", "relationship")
    # 전체 블록은 R-05, 그 밖의 기간 섹션은 세운 충 해가 있을 때만(연도별 상세는 그 해만).
    assert _sections(love, _HEAD) == ["R-05", "R-05-Y2027", "R-06"]
    assert "2027년 丁未 = 세운이 일지를 충하는 해다" in love["R-05"]
    assert "- 본 기간: 2027~2027년" in love["R-05-Y2027"]
    # 충이 없는 명식 — 전체 블록 섹션에만 '없다' 줄이 실린다.
    calm = _bodies(_N, "RPT_FOCUS", "relationship")
    assert _sections(calm, _HEAD) == ["R-05"]
    assert "일지를 충하는 대운·세운이 없다" in calm["R-05"]
    # 반례 — 재물 테마에는 어느 섹션에도 없다.
    assert _sections(_bodies(_S, "RPT_FOCUS", "wealth"), _HEAD) == []
    # 한해풀이 — 관계·가정 흐름 섹션에 그 해만.
    year = _bodies(_S, "RPT_YEAR", None, "2027-01-01", "2027-12-31")
    assert _sections(year, _HEAD) == ["Y-08"]
    # 끄면 실리지 않는다.
    monkeypatch.setattr(period_v2_config, "MARRIAGE_DECISION_WINDOW_ENABLED", False)
    assert _sections(_bodies(_S, "RPT_FOCUS", "relationship"), _HEAD) == []


def test_report_daewoon_tag_stays_in_relationship_and_general_sections() -> None:
    def tagged(body: str) -> list[str]:
        return [ln for ln in body.splitlines() if _TAG in ln]

    love = _bodies(_O, "RPT_FOCUS", "relationship")
    assert "R-05" in _sections(love, _TAG)
    # 일지 辰을 충하는 戌 대운 줄에만 붙는다(대운표는 생애 전체라 지난·먼 대운도 같은 기준).
    rows = tagged(love["R-05"])
    assert rows and all(ln.startswith("대운 ") and ln[4] == "戌" for ln in rows)
    calm = tagged(_bodies(_N, "RPT_FOCUS", "relationship")["R-05"])
    assert all(ln.startswith("대운 ") and ln[4] == "巳" for ln in calm)  # 일지 亥 ← 巳
    # 반례 — 재물 테마의 대운표에는 붙지 않는다(배우자성 대운 통설 라벨만 종전대로).
    assert _sections(_bodies(_O, "RPT_FOCUS", "wealth"), _TAG) == []


def _pair_bodies(relation: str) -> dict[str, str]:
    spec = ReportSpec(
        product_code="RPT_FOCUS",
        subjects=[
            SubjectRef(kind=SubjectKind.SELF, label="본인"),
            SubjectRef(
                kind=SubjectKind.INLINE_TEMP, label="남친",
                inline_birth=InlineBirth(date="1990-08-02", time="07:10", gender="M"),
                relation_type=relation,
            ),
        ],
        topic="relationship", period=ReportPeriod(start="2026-12", end="2031-12"),
    )
    data = _ReportData(_S, spec, _TODAY, owner_id=None, subject_id=None, partner_birth=_N)
    plans = _expand_report_plans(build_section_plans(spec), data)
    return {p.section_id: build_section_context(p, spec, data).body_prompt for p in plans}


def test_pair_report_carries_pair_block_only_for_romantic_relation() -> None:
    romance = _pair_bodies("romance")
    assert _sections(romance, _PAIR_HEAD) == ["RP-06"]
    assert _sections(romance, _HEAD) == ["RP-06", "RP-06-Y2027", "RP-07"]
    assert "- 2027년(본인) — 한 사람만" in romance["RP-06"]
    # 반례 — 부모·자식 궁합에는 결혼 결정 블록도 대운 꼬리표도 없다.
    parent = _pair_bodies("parent")
    assert _sections(parent, _HEAD) == [] and _sections(parent, _PAIR_HEAD) == []
    assert _sections(parent, _TAG) == []


def test_married_profile_gets_no_block() -> None:
    spec = _spec("RPT_FOCUS", "relationship", "2026-12-01", "2031-12-31")
    data = _ReportData(_S, spec, _TODAY, owner_id=None, subject_id=None)
    assert data.marriage_decision_lines([])[0].startswith(_HEAD)
    data.relationship_status = "married"
    assert data.marriage_decision_lines([]) == []
