"""재물 창고 층 — 원국 갖춤·그 해의 작용·이어지는 기간·치르는 것(2026-12-10).

SSOT: doc/v2_2/EXTERNAL_TEXT_GAP_WEALTH_STORAGE_YEAR.md. 반례가 있는 단언만 둔다.
픽스처는 조건으로 탐색한 합성 명식이다(실제 인물의 생년월일이 아니다).
"""

from __future__ import annotations

import json
from datetime import date, time
from pathlib import Path

import pytest

from saju_api.services import report_service as report_svc
from saju_api.services.manse_service import calculate
from saju_engines import daily_ilju_fortune as daily
from saju_engines import period_v2_config
from saju_engines import simple_reading as S
from saju_engines import wealth_storage as ws
from saju_engines.daily_fortune_v2 import compute_board_v2
from saju_engines.dictionaries import (
    WEALTH_STORAGE_TEXT_IDS,
    WealthStorageTextFile,
    _lint_wealth_storage_text,
)
from saju_engines.pattern_transit import daewoon_ganji_by_year
from saju_engines.storage_gates import STORE
from saju_engines.wealth_lecture import wealth_vessel_lines
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.constants import STEM_ELEMENT, hidden_stems_for
from saju_shared_types.enums import Branch, HiddenStemType, Stem

_TEXT_FILE = (
    Path(ws.__file__).resolve().parents[3] / "dictionaries" / "interpretations"
    / "wealth_storage_text.json"
)


def _birth(d: str, hour: int, gender: str = "male") -> BirthInput:
    y, m, dd = (int(x) for x in d.split("-"))
    return BirthInput(
        birth_date=date(y, m, dd), birth_time=time(hour, 30), birth_place_name="서울",
        gender=gender,
    )


# 乙巳 己卯 辛未 壬辰 — 辛 일간(재성 木): 천간 乙·창고 未(고)·辰(여기 乙)·왕지 卯.
_METAL = _birth("1965-03-18", 9)
# 丙午 辛卯 癸未 壬戌 — 癸 일간(재성 火): 천간 丙·창고 戌(고)·未(여기 丁)·왕지 午, 원국 재생살.
_WATER = _birth("1966-03-25", 21)
# 甲辰 丁丑 戊辰 壬子 — 戊 일간(재성 水): 천간 壬·창고 辰(고)·丑(여기 癸)·왕지 子.
_EARTH = _birth("1965-01-14", 1)
# 乙巳 乙酉 丁丑 庚戌 — 丁 일간(재성 金): 천간 庚·창고 丑(고)·戌(여기 辛)·왕지 酉.
_FIRE = _birth("1965-09-20", 21)
# 乙巳 戊寅 甲辰 甲戌 — 甲 일간(재성 土): 천간 戊·지지 土 辰·戌·월지 寅(봄생).
_WOOD = _birth("1965-02-19", 21)
# 乙巳 戊寅 己丑 壬申 — 己 일간: 천간 壬·창고 丑만(왕지 子 없음) → base.
_BASE = _birth("1965-02-04", 17)
# 丙午 癸巳 辛未 戊子 — 辛 일간: 창고 未만(천간 甲·乙 없음) → store_only.
_STORE_ONLY = _birth("1966-05-12", 1)
# 甲辰 丁丑 癸亥 壬子 — 癸 일간: 천간 丁만(창고 戌·未 없음) → stem_only.
_STEM_ONLY = _birth("1965-01-09", 1)
# 乙巳 戊寅 戊戌 甲寅 — 戊 일간: 천간 壬·癸도 창고 辰·丑도 없음 → 판정하지 않는다.
_NONE = _birth("1965-02-13", 5)


@pytest.fixture(scope="module")
def texts() -> dict:
    return json.loads(_TEXT_FILE.read_text(encoding="utf-8"))


def _kinds(birth: BirthInput, ganji: str, level: str = "year") -> list[str]:
    return [a.kind for a in ws.wealth_storage_actions(calculate(birth), level, ganji)]


# ── 표·사전 ──────────────────────────────────────────────────────────


def test_tables_follow_engine_constants() -> None:
    """고는 창고표의 역이고, 여기 창고는 그 지지의 여기가 재성 오행이며 방합의 끝 글자다."""
    for el, vault in ws.VAULT.items():
        assert el in STORE[vault]
    for el, residue in ws.RESIDUE.items():
        hidden = next(
            st for st, kind, _w in hidden_stems_for(Branch(residue))
            if kind is HiddenStemType.RESIDUAL
        )
        assert str(STEM_ELEMENT[hidden]) == el
        assert ws.SEASON[el][-1] == residue and ws.SEASON[el][1] == ws.PEAK[el]
        assert residue != ws.VAULT[el]  # 두 글자는 서로 다른 지지다
    assert "土" not in ws.RESIDUE  # 재성이 土면 여기 창고를 따로 두지 않는다


def test_dictionary_lint_and_coverage(texts) -> None:
    assert _lint_wealth_storage_text(WealthStorageTextFile.model_validate(texts)) == []
    assert set(ws.load_wealth_storage_text()) == set(WEALTH_STORAGE_TEXT_IDS)


@pytest.mark.parametrize(("mutate", "needle"), [
    (lambda d: d["items"].pop(), "id 집합"),
    (lambda d: d["items"][2].__setitem__(
        "text", "창고가 움직이면 반드시 재물이 들어온다."), "단정 어휘"),
    (lambda d: next(i for i in d["items"] if i["id"] == "daily_enter").__setitem__(
        "text", "사주 천간에 {stems} 글자가 있으면 {this}에는 거두어 넣는 해가 된다."), "해요체"),
    (lambda d: next(i for i in d["items"] if i["id"] == "daily_open_clash").__setitem__(
        "text", "지지에 {branch} 글자가 있으면 창고가 열릴 계기가 생기기 쉬워요."), "자리표"),
])
def test_lint_catches_bad_entries(texts, mutate, needle: str) -> None:
    """반례 — 항목 누락·단정 어휘·화면 문장의 평서체·자리표 누락."""
    data = json.loads(json.dumps(texts))
    mutate(data)
    errors = _lint_wealth_storage_text(WealthStorageTextFile.model_validate(data))
    assert any(needle in e for e in errors), errors


# ── 원국 갖춤(P1) ────────────────────────────────────────────────────


@pytest.mark.parametrize(("birth", "grade"), [
    (_METAL, "full"), (_WATER, "full"), (_EARTH, "full"), (_FIRE, "full"), (_WOOD, "full"),
    (_BASE, "base"), (_STORE_ONLY, "store_only"), (_STEM_ONLY, "stem_only"),
])
def test_natal_grade_counts_what_the_chart_has(birth: BirthInput, grade: str) -> None:
    natal = ws.wealth_storage_natal(calculate(birth))
    assert natal is not None and natal.grade == grade


def test_natal_line_names_both_stores_and_missing_parts(texts) -> None:
    """두 글자를 모두 창고로 부르고, 빠진 요건은 '없음'으로 그대로 적는다."""
    by_id = {i["id"]: i["text"] for i in texts["items"]}
    line = ws.wealth_storage_natal_lines(calculate(_METAL))[0]
    assert line.startswith(ws.NATAL_MARK)
    assert "① 천간 재성 연간 乙" in line
    assert "未(일지 — 木의 고)·辰(시지 — 여기에 乙을 품은 창고)" in line
    assert "③ 재성의 뿌리(왕지 卯) 월지 卯" in line
    # 득실은 재성의 역할로 가른다 — 이 명식의 木은 구신이라 부담 문장이 붙는다.
    assert line.endswith(f"{by_id['grade_full']} {by_id['role_bad']}")
    store_only = ws.wealth_storage_natal_lines(calculate(_STORE_ONLY))[0]
    assert "① 천간 재성 없음" in store_only and "왕지 卯) 없음" in store_only
    assert by_id["grade_store_only"] in store_only
    # 재성이 土인 명식은 지지 土의 수와 봄생 여부를 적고 등급 문구도 따로 쓴다.
    wood = ws.wealth_storage_natal_lines(calculate(_WOOD))[0]
    assert "② 지지 土 2개(辰(일지)·戌(시지))" in wood and "월지 寅" in wood
    assert wood.endswith(f"{by_id['grade_earth_full']} {by_id['role_good']}")
    # 반례: 재성이 한신이면 득실 문장을 붙이지 않는다.
    neutral = ws.wealth_storage_natal_lines(calculate(_STEM_ONLY))[0]
    assert neutral.endswith(by_id["grade_stem_only"])


def test_no_line_without_wealth_stem_and_store() -> None:
    """반례 — 드러난 재성도 창고 글자도 없으면 판정하지 않는다(줄·블록 모두 없음)."""
    r = calculate(_NONE)
    assert ws.wealth_storage_natal(r) is None
    assert ws.wealth_storage_natal_lines(r) == []
    assert ws.wealth_storage_block(r, [2027], daewoon_ganji_by_year(r)) == []


def test_hour_unknown_is_not_judged() -> None:
    unknown = BirthInput(
        birth_date=date(1965, 3, 18), birth_time=None, birth_place_name="서울", gender="male",
    )
    r = calculate(unknown)
    assert ws.wealth_storage_natal(r) is None and ws.wealth_storage_block(r, [2027]) == []


def test_vessel_lines_carry_the_natal_line_before_growth_lines() -> None:
    """재물 그릇 해설에 갖춤 줄이 한 번 실리고, 분류 줄은 맨 앞·관점 줄은 맨 끝 그대로다."""
    r = calculate(_METAL)
    lines = wealth_vessel_lines(r)
    assert sum(ln.startswith(ws.NATAL_MARK) for ln in lines) == 1
    assert lines[0].startswith("재물 그릇 분류(원국 해설 — 판정 아님)")
    assert not any(ln.startswith(ws.NATAL_MARK) for ln in wealth_vessel_lines(calculate(_NONE)))


def test_flag_off_removes_every_line(monkeypatch) -> None:
    r = calculate(_METAL)
    assert ws.wealth_storage_block(r, [2027])
    monkeypatch.setattr(period_v2_config, "WEALTH_STORAGE_ENABLED", False)
    assert ws.wealth_storage_natal_lines(r) == []
    assert ws.wealth_storage_block(r, [2027]) == []
    assert ws.wealth_storage_daewoon_lines(r, "庚戌") == []
    assert ws.wealth_storage_condition_lines(Stem("辛"), Branch("未"), scope="올해") == []
    assert not any(ln.startswith(ws.NATAL_MARK) for ln in wealth_vessel_lines(r))


# ── 그 해의 작용(P2) ─────────────────────────────────────────────────


@pytest.mark.parametrize(("birth", "kinds"), [
    (_METAL, ["enter"]),  # 未 = 木의 고가 옴 → 드러난 乙을 거두어 넣음
    (_WATER, ["open_punish", "tougan"]),  # 戌未 형 + 천간 丁
    (_EARTH, ["reveal_clash"]),  # 丑未 충 → 여기 癸가 드러날 계기(새 판정)
    (_FIRE, ["open_clash", "reveal_punish"]),  # 丑未 충(고) + 戌未 형(여기 창고)
    (_WOOD, ["open_punish"]),  # 戌(土의 고)을 未가 형
])
def test_2027_actions_match_the_five_groups(birth: BirthInput, kinds: list[str]) -> None:
    assert _kinds(birth, "丁未") == kinds


def test_actions_only_when_the_luck_glyph_touches_a_store() -> None:
    """반례 — 창고와 관계없는 해는 작용이 없고, 육합은 열림이 아니라 묶임이다."""
    assert _kinds(_METAL, "戊申") == []
    assert _kinds(_METAL, "丙午") == ["bound"]  # 午未 합
    # 辰–未는 표준 관계표에 없다 — 여기 창고 辰은 未의 해에 움직이지 않는다.
    assert "reveal_clash" not in _kinds(_METAL, "丁未")
    assert _kinds(_METAL, "庚戌") == ["open_punish", "reveal_clash"]  # 戌未 형 + 辰戌 충


def test_store_arriving_open_when_its_clash_is_in_the_chart() -> None:
    """운에서 온 고가 원국 글자와 충이면 넣는 해가 아니라 열린 채 들어오는 해다."""
    assert _kinds(_WOOD, "庚戌") == ["arrive_open"]  # 원국 辰과 충
    r = calculate(_WATER)
    acts = ws.wealth_storage_actions(r, "year", "庚戌")
    assert [a.kind for a in acts] == ["reveal_punish", "enter"]  # 원국에 辰 없음 → 거두어 넣음
    assert "원국에 드러난 재성[연간 丙]" in acts[1].text


def test_entering_needs_a_visible_wealth_glyph() -> None:
    """반례 — 드러난 재성이 없으면 고가 와도 거두어 넣을 것이 없다."""
    assert _kinds(_STORE_ONLY, "丁未") == []
    # 창고 글자가 없어도 드러난 재성(丁)이 있으면 운에서 온 고(戌)가 작용한다 — 이 명식은 원국 辰과
    # 충이라 넣는 해가 아니라 열린 채 들어오는 해다.
    assert _kinds(_STEM_ONLY, "庚戌") == ["arrive_open"]


def test_daewoon_peak_supplements_missing_root() -> None:
    """원국에 왕지가 없을 때만 대운 지지의 왕지를 보탬으로 적는다(세운은 아니다)."""
    # 己 일간의 丑은 고가 아니라 여기 창고다 — 子丑 합은 묶임으로 읽지 않고 왕지 보탬만 남는다.
    assert _kinds(_BASE, "甲子", level="daewoon") == ["peak_daewoon"]
    assert "peak_daewoon" not in _kinds(_BASE, "甲子", level="year")
    assert "peak_daewoon" not in _kinds(_EARTH, "甲子", level="daewoon")  # 원국에 子 있음


# ── 이어지는 기간(P3) ────────────────────────────────────────────────


@pytest.mark.parametrize(("dm", "status", "start", "end", "years"), [
    ("庚", "last", 2027, 2027, [2027]),  # 未 = 木의 고 — 한 해
    ("壬", "last", 2025, 2027, [2027, 2030]),  # 乙巳·丙午·丁未 뒤 2030 庚戌에 다시
    ("戊", "ahead", 2031, 2033, [2031, 2032]),  # 4년 뒤부터(창 밖 2033까지 이어짐)
    ("丙", "ahead", 2028, 2031, [2028, 2029, 2030, 2031]),
    ("甲", "running", 2027, 2030, [2027, 2028, 2029, 2030]),
])
def test_flow_span_from_2027(dm: str, status: str, start: int, end: int, years: list[int]) -> None:
    span = ws.wealth_flow_span(dm, 2027)
    assert span is not None
    assert (span.status, span.run_start, span.run_end) == (status, start, end)
    assert [h.year for h in span.hits] == years


def test_flow_span_details_and_counterexamples() -> None:
    metal = ws.wealth_flow_span("庚", 2027)
    water = ws.wealth_flow_span("壬", 2027)
    fire = ws.wealth_flow_span("丙", 2027)
    assert metal is not None and water is not None and fire is not None
    # 마지막 해가 창고·계절 끝 글자면 거두어 넣는 해다. 반례: 辛亥(천간만)로 끝나는 흐름.
    assert metal.harvest and water.harvest and not fire.harvest
    assert [h.year for h in water.later] == [2030]
    # 흐름 바로 다음 해가 인성 세운일 때만 전환 줄. 반례: 丙의 2032 壬子는 관성이다.
    assert metal.shift_year is not None and metal.shift_year.ganji == "戊申"
    assert water.shift_year is not None and water.shift_year.reasons == ["지지 申"]
    assert fire.shift_year is None
    # 반례: 2028~2033년 세운에는 木 기운이 드는 해가 없다 — 줄을 내지 않는다.
    assert ws.wealth_flow_span("庚", 2028) is None
    line = ws.wealth_flow_span_line(water)
    assert "2027년은 2025년부터 이어진 火 흐름의 마지막 해다" in line
    assert "그 뒤 2030 庚戌에 다시 든다" in line
    assert "1년 뒤 2028년부터 2031년까지 4년 이어진다" in ws.wealth_flow_span_line(fire)


# ── 블록(P4·P5 포함) ─────────────────────────────────────────────────


def _block(birth: BirthInput, years: list[int], **kw) -> list[str]:
    r = calculate(birth)
    return ws.wealth_storage_block(r, years, daewoon_ganji_by_year(r), **kw)


def test_block_shape_and_cost_lines(texts) -> None:
    by_id = {i["id"]: i["text"] for i in texts["items"]}
    block = _block(_FIRE, [2027])
    assert block[0] == by_id["header"] and block[-1] == by_id["rule"]
    assert block[1].startswith(ws.NATAL_MARK)
    year_line = next(ln for ln in block if ln.startswith("세운 丁未 2027년: "))
    assert "원국 丑(金 창고)을 충 → " + by_id["act_open_clash"] in year_line
    assert "원국 戌(여기에 辛을 품은 창고)을 형 → " + by_id["act_reveal_punish"] in year_line
    cost = next(ln for ln in block if ln.startswith("치르는 것·쓰는 법: "))
    for key in ("cost_clash", "cost_punish", "cost_break", "cost_misuse"):
        assert by_id[key] in cost
    assert by_id["cost_enter"] not in cost
    # 반례: 丑戌 형은 파가 아니다 — 파 문구는 戌未일 때만.
    cost_2030 = next(ln for ln in _block(_FIRE, [2030]) if ln.startswith("치르는 것"))
    assert by_id["cost_punish"] in cost_2030 and by_id["cost_break"] not in cost_2030
    # 거두어 넣는 해는 넣는 해의 문구만(충·형 문구와 '잘못 쓸 때' 문구 없음).
    cost_enter = next(ln for ln in _block(_METAL, [2027]) if ln.startswith("치르는 것"))
    assert cost_enter == f"치르는 것·쓰는 법: {by_id['cost_enter']}"
    # 재성이 土인 명식은 속도·기복 문구가 붙는다. 반례: 다른 일간에는 없다.
    assert any(by_id["cost_earth"] in ln for ln in _block(_WOOD, [2027]))
    assert not any(by_id["cost_earth"] in ln for ln in block)


def test_block_options_and_year_cap() -> None:
    full = _block(_WATER, [2027])
    assert any(ln.startswith("재성 흐름(세운 2027–2032년") for ln in full)
    assert not any(ln.startswith("재성 흐름") for ln in _block(_WATER, [2027], span=False))
    assert not any(ln.startswith(ws.NATAL_MARK) for ln in _block(_WATER, [2027], natal=False))
    # 작용이 없는 해는 세운 줄을 내지 않는다(없다고 적지도 않는다) — 머리말·갖춤 줄·규칙만 남는다.
    quiet = _block(_METAL, [2028], span=False)
    assert len(quiet) == 3 and quiet[1].startswith(ws.NATAL_MARK)
    assert _block(_METAL, [2028], span=False, natal=False) == []
    # 해가 많으면 앞에서부터 상한까지만 본다.
    many = _block(_EARTH, list(range(2027, 2040)))
    assert not any(ln.startswith("세운 癸丑 2033년") for ln in many)


def test_resource_year_after_flow_and_wealth_feeds_killing(texts) -> None:
    by_id = {i["id"]: i["text"] for i in texts["items"]}
    water = _block(_WATER, [2027])
    assert f"2028 戊申(지지 申 = 인성): {by_id['shift_resource']}" in water
    assert f"주의: {by_id['caution_wealth_feeds_killing']}" in water
    # 반례: 같은 명식이라도 창고가 움직이지 않는 해에는 재생살 주의 줄이 없다(대운 층을 빼고 본다 —
    # 이 명식의 현재 대운 丁酉는 천간 丁이 창고 속 재성을 드러내 그 자체로 움직임이다).
    quiet = ws.wealth_storage_block(calculate(_WATER), [2028])
    assert quiet and not any(ln.startswith("주의: ") for ln in quiet)
    assert any(ln.startswith("주의: ") for ln in _block(_WATER, [2028]))
    # 반례: 재생살이 없는 명식은 창고가 움직여도 주의 줄이 없다.
    assert not any(ln.startswith("주의: ") for ln in _block(_FIRE, [2027]))


def test_daewoon_page_lines_only_when_the_decade_acts() -> None:
    r = calculate(_EARTH)
    lines = ws.wealth_storage_daewoon_lines(r, "癸未")
    assert lines and lines[2].startswith("대운 癸未: ")
    assert "원국 丑(여기에 癸를 품은 창고)을 충" in lines[2]
    assert not any(ln.startswith("재성 흐름") for ln in lines)  # 대운 페이지에는 기간 줄 없음
    assert ws.wealth_storage_daewoon_lines(r, "丙申") == []  # 반례: 창고를 건드리지 않는 대운


# ── 오늘의 운세 올해 패널 조건 줄 ─────────────────────────────────────


def test_panel_condition_lines_for_a_store_year(texts) -> None:
    by_id = {i["id"]: i["text"] for i in texts["items"]}

    def lines(stem: str, branch: str) -> list[str]:
        return ws.wealth_storage_condition_lines(Stem(stem), Branch(branch), scope="올해")

    assert lines("辛", "未") == [by_id["daily_enter"].format(this="올해", stems="갑(甲)·을(乙)")]
    assert lines("癸", "未") == [
        by_id["daily_open_punish"].format(this="올해", stems="병(丙)·정(丁)", branch="술(戌)")
    ]
    assert lines("己", "未") == [
        by_id["daily_reveal_clash"].format(this="올해", stems="임(壬)·계(癸)", branch="축(丑)")
    ]
    fire = lines("丁", "未")
    assert len(fire) == 2 and "축(丑)" in fire[0] and "술(戌)" in fire[1]
    wood = lines("甲", "未")
    assert len(wood) == 2 and wood[1] == by_id["daily_earth"].format(
        this="올해", stems="무(戊)·기(己)",
    )
    # 반례: 창고 글자가 아닌 해(午·申)는 어느 일간에도 줄이 없다.
    assert all(lines(s.value, "午") == [] and lines(s.value, "申") == [] for s in Stem)
    for line in (*fire, *wood):
        assert line.endswith("요.") and "반드시" not in line


def test_board_year_panel_carries_the_store_line_only_in_store_years() -> None:
    """보드의 올해 패널 — 未년(2027-03-01)에는 일간마다 조건 줄이 붙고 午년(2026-11-23)에는 없다.

    조건 줄 함수(`year_condition_lines`) 자체는 그대로다(사전 버전별 계약 불변).
    """

    def board(d: date):
        return compute_board_v2(daily.build_day_context(d), daily.load_daily_dicts_for(d))

    mar, nov = board(date(2027, 3, 1)), board(date(2026, 11, 23))
    metal = next(f for f in mar.year_flow if f.day_stem_ko == "신")
    assert sum("재물을 거두어 창고에" in c for c in metal.conditions) == 1
    assert all(any("창고" in c for c in f.conditions) for f in mar.year_flow)
    assert not any("창고" in c for f in nov.year_flow for c in f.conditions)
    simple, _month = S._current_layers()
    assert simple is not None
    assert not any(
        "창고" in ln for ln in S.year_condition_lines(Stem("辛"), Stem("丁"), Branch("未"), simple)
    )


# ── 채팅·리포트 배선 ─────────────────────────────────────────────────


def test_chat_prompt_carries_block_for_wealth_question_only() -> None:
    """채팅 dry-run — 재물 질문 프롬프트에 블록 1회·갖춤 줄 1회, 직업 질문에는 싣지 않는다."""
    from saju_api.services import chat_service

    today = date(2026, 12, 10)
    wealth = chat_service.chat(_FIRE, "2027년 재물운 어때?", today=today, dry_run=True)
    text = wealth.prompt_preview or ""
    assert text.count(ws.HEADER_MARK) == 1 and text.count(ws.NATAL_MARK) == 1
    assert "세운 丁未 2027년: 원국 丑(金 창고)을 충" in text
    assert "재성 흐름(세운 2027–2032년, 재성 金)" in text
    career = chat_service.chat(_FIRE, "내년에 이직할 수 있을까?", today=today, dry_run=True)
    assert ws.HEADER_MARK not in (career.prompt_preview or "")
    # 긴 범위 질문은 올해부터 앞 여섯 해만 본다 — 기간 줄의 기준 해가 올해다.
    decade = chat_service.chat(_FIRE, "앞으로 10년 재물 흐름 알려줘", today=today, dry_run=True)
    long_text = decade.prompt_preview or ""
    assert long_text.count(ws.HEADER_MARK) == 1
    assert "재성 흐름(세운 2026–2031년, 재성 金)" in long_text
    assert "세운 丁未 2027년: 원국 丑(金 창고)을 충" in long_text
    # 반례: 드러난 재성도 창고 글자도 없는 명식은 재물 질문에도 블록이 없다.
    none = chat_service.chat(_NONE, "2027년 재물운 어때?", today=today, dry_run=True)
    assert ws.HEADER_MARK not in (none.prompt_preview or "")


def test_report_services_wire_the_layer() -> None:
    """리포트 — 재물 섹션 강의 블록과 총운 대운별 페이지가 같은 모듈을 부른다."""
    src = (Path(report_svc.__file__).resolve().parent / "report_service.py").read_text("utf-8")
    assert src.count("data.wealth_storage_lines(") == 2  # 연도별 상세 + 재물 섹션
    assert src.count("wealth_storage_daewoon_lines(self.result, dw.ganji)") == 1


def test_report_data_block_uses_governing_years() -> None:
    """리포트 데이터 — 달 라벨은 관할 세운으로 옮겨 블록을 만든다(2028-01 = 丑월은 2027년 세운)."""
    from saju_shared_types.intent import SubjectKind, SubjectRef
    from saju_shared_types.report import ReportPeriod, ReportSpec

    spec = ReportSpec(
        product_code="RPT_FOCUS",
        subjects=[SubjectRef(kind=SubjectKind.SELF, label="회원")],
        topic="wealth", period=ReportPeriod(start="2026-12", end="2031-12"),
    )
    data = report_svc._ReportData(_FIRE, spec, date(2026, 12, 10))
    lines = data.wealth_storage_lines(["2027-05", "2028-01"])
    assert lines[0].startswith(ws.HEADER_MARK) and lines[1].startswith(ws.NATAL_MARK)
    assert sum(ln.startswith("세운 ") for ln in lines) == 1
    assert any(ln.startswith("세운 丁未 2027년: ") for ln in lines)
    assert any(ln.startswith("재성 흐름(세운 2027–2032년") for ln in lines)
    assert data.wealth_storage_lines([]) == []  # 반례: 기간 라벨이 없으면 블록도 없다
    assert ws.wealth_storage_years(["2027", "2027-01", "2027-02-03", "x"]) == [2026, 2027]
