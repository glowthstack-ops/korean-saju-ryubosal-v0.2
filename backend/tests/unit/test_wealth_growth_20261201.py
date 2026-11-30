"""재물을 키우는 행동 층 — 정재 천간의 장생지와 그 십성(2026-12-01 데굴님 제공 규칙).

데굴님: "계수일간이면 병화가 정재, 병화는 인목에서 장생, 인목은 상관 → 상관에 해당하는 행동이
재물운을 키운다" · "정화 일간은 경금→사화(겁재 — 인간관계), 정사일주는 인간관계를 잘 해 나가야" ·
"병화일간의 정재는 신금, 신금의 장생은 자수, 자수는 정관" · "대운, 세운, 월운, 일운 모두 적용" ·
"초년 청년 중년 말년 시기로도" · "정관은 외부 평가를 크게 의식" · "일간별 고정 팁 정도로도 충분".

성공 조건
- 일간 10종의 글자·십성이 주신 세 예시와 일치하고 양순음역 표에서만 나온다(사전에 표가 없다).
- 원국 줄: 행동 문장 + 그 글자의 원국 자리(연 초년·월 청년·일 중년·시 말년, 일지는 따로 강조).
- 운 줄: 대운·세운·월운·일운 지지가 그 글자일 때만, 층에 맞는 문장으로.
- 그 십성군이 넘치거나 그 오행이 기신·구신이면 guard, 운 지지 오행이 기신·구신이면 부담 문장.
- 서술 전용 — 재물 그릇 분류·점수는 그대로. 끄면 종전 출력과 같다.
- 오늘의 운세: 일간별 고정 팁 한 줄(해요체·용어 없음)을 서비스가 덧붙이고 카드는 건드리지 않는다.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from saju_api.services import daily_fortune_service as svc
from saju_api.services.manse_service import calculate
from saju_engines import daily_ilju_fortune as v1
from saju_engines import period_v2_config
from saju_engines import wealth_growth as wg
from saju_engines.dictionaries import WealthGrowthTextFile, _lint_wealth_growth_text
from saju_engines.wealth_lecture import (
    _texts,
    wealth_period_block,
    wealth_period_texts,
    wealth_vessel,
    wealth_vessel_lines,
)
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.constants import STEM_KO
from saju_shared_types.daily_fortune import DailyFortuneBoard
from saju_shared_types.enums import Stem

_PATH = (
    Path(__file__).resolve().parents[2]
    / "dictionaries" / "interpretations" / "wealth_growth_text.json"
)

# 탐색으로 잡은 명식(2026-12-01, 10시·서울·남).
# 주석 = (일간, 글자, 십성, 원국 자리, 그 군 비중, 글자 오행 역할)
_ABSENT = "1980-01-01"  # 癸 寅 상관, 자리 없음, 3%, 용신
_BURDEN = "1980-01-03"  # 乙 寅 겁재, 자리 없음, 6%, 구신
_EXCESS = "1980-01-04"  # 丙 子 정관, 월지·일지, 50%, 한신
_YEAR = "1980-02-06"  # 己 申 상관, 연지, 37%(넘침), 한신
_MONTH = "1980-02-10"  # 癸 寅 상관, 월지, 15%, 구신
_DINGSI = "1980-02-14"  # 丁巳 일주 — 巳 겁재, 일지·시지, 23%, 한신
_CLEAN_DAEWOON = "1977-03-06"  # 壬 酉 정인, 자리 없음, 9%, 용신 — 丁酉 대운(2027–2037)


def _chart(d: str, *, hour_unknown: bool = False):
    return calculate(BirthInput(
        birth_date=date.fromisoformat(d),
        birth_time=None if hour_unknown else "10:00:00",
        birth_time_unknown=hour_unknown, birth_place_name="서울", gender="male",
    ))


@pytest.fixture(scope="module")
def texts() -> dict:
    return json.loads(_PATH.read_text(encoding="utf-8"))


# ── 계산 ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize(("dm", "wealth", "branch", "god"), [
    ("甲", "己", "酉", "정관"), ("乙", "戊", "寅", "겁재"), ("丙", "辛", "子", "정관"),
    ("丁", "庚", "巳", "겁재"), ("戊", "癸", "卯", "정관"), ("己", "壬", "申", "상관"),
    ("庚", "乙", "午", "정관"), ("辛", "甲", "亥", "상관"), ("壬", "丁", "酉", "정인"),
    ("癸", "丙", "寅", "상관"),
])
def test_growth_table_matches_given_examples(dm: str, wealth: str, branch: str, god: str) -> None:
    """일간 10종 — 주신 예시(癸→寅 상관, 丁→巳 겁재, 丙→子 정관)와 양순음역 표가 일치한다."""
    g = wg.wealth_growth(Stem(dm))
    assert (g.wealth_stem.value, g.branch.value, g.god) == (wealth, branch, god)


def test_yin_stem_wealth_uses_reverse_order_not_element_birthplace() -> None:
    """반례 — 오행 기준(양간 장생지)이면 丙 일간은 巳(비견)다. 주신 예시는 子(정관)다."""
    assert wg.wealth_growth(Stem("丙")).branch.value == "子"
    assert wg.wealth_growth(Stem("丙")).branch.value != "巳"


# ── 사전 ─────────────────────────────────────────────────────────────


def _lint(data: dict) -> list[str]:
    return _lint_wealth_growth_text(WealthGrowthTextFile.model_validate(data))


def test_dictionary_lint_and_coverage(texts) -> None:
    """사전이 검사를 통과하고 십성 네 가지가 엔진 계산과 같다. 정관 문장은 외부 평가를 짚는다."""
    assert _lint(texts) == []
    assert set(texts["gods"]) == {wg.wealth_growth(s).god for s in Stem}
    assert "평가" in texts["gods"]["정관"]["action"] and "평가" in texts["gods"]["정관"]["daily"]
    assert "관계" in texts["gods"]["겁재"]["action"]


@pytest.mark.parametrize(("mutate", "needle"), [
    (lambda d: d["gods"].pop("정인"), "커버리지"),
    (lambda d: d["gods"].__setitem__("식신", d["gods"]["상관"]), "커버리지"),
    (lambda d: d["gods"]["겁재"].__setitem__("group", "output"), "군이 아님"),
    (lambda d: d["gods"]["상관"].__setitem__("daily", "재주를 내보이면 재물이 큰다."), "해요체"),
    (lambda d: d["gods"]["상관"].__setitem__("daily", "상관의 재주가 재물을 키워요."), "명리 용어"),
    (lambda d: d["gods"]["상관"].__setitem__("daily", "가" * 79 + "요."), "자 > 80"),
    (lambda d: d["arrival"].__setitem__(
        "daewoon", "이 대운에는 반드시 재물이 안정되는 때로 본다."), "단정 어휘"),
    (lambda d: d["gods"]["정관"].__setitem__(
        "action", "약속을 지키면 무조건 재물이 커지는 결로 본다 — 평판을 관리한다."), "단정 어휘"),
])
def test_lint_catches_bad_entries(texts, mutate, needle: str) -> None:
    """반례 — 누락·엔진에 없는 십성·군 불일치·평서체 화면 문장·용어 노출·길이·단정."""
    data = json.loads(json.dumps(texts))
    mutate(data)
    errors = _lint(data)
    assert any(needle in e for e in errors), errors


# ── 원국 줄 ──────────────────────────────────────────────────────────


def test_static_lines_name_chain_and_action(texts) -> None:
    """행동 줄에 일간·정재·장생지·십성과 행동 문장이 실린다. 판정이 아니라는 표지도 함께."""
    lines = wg.wealth_growth_lines(_chart(_ABSENT))
    assert len(lines) == 2
    assert lines[0].startswith(wg.STATIC_HEADER) and "판정 아님" in lines[0]
    assert "일간 癸 · 정재 丙 · 정재의 장생지 寅 · 그 지지의 십성(일간 기준) 상관" in lines[0]
    assert texts["gods"]["상관"]["action"] in lines[0]
    assert texts["gods"]["상관"]["guard"] not in lines[0]  # 3%·용신 — guard 아님
    assert "원국 지지에는 없다" in lines[1] and texts["natal"]["absent"] in lines[1]


def test_day_branch_gets_its_own_emphasis(texts) -> None:
    """丁巳 일주 — 일지는 '평생 곁에 두고 쓰는 자리' 문장, 시지는 그 밖의 자리 문장."""
    line = wg.wealth_growth_lines(_chart(_DINGSI))[1]
    assert f"일지(중년 51~75세 무렵) — {texts['natal']['day']}" in line
    assert f"시지(말년 76~100세 무렵) — {texts['natal']['other']}" in line
    assert "없다" not in line.split("—")[0]


@pytest.mark.parametrize(("d", "spot"), [
    (_YEAR, "연지(초년 0~25세 무렵)"), (_MONTH, "월지(청년 26~50세 무렵)"),
])
def test_other_palaces_carry_their_life_stage(texts, d: str, spot: str) -> None:
    line = wg.wealth_growth_lines(_chart(d))[1]
    assert f"{spot} — {texts['natal']['other']}" in line
    assert texts["natal"]["day"] not in line  # 반례 — 일지 강조 문장은 일지에만


def test_hour_unknown_does_not_claim_absence_of_hour_branch(texts) -> None:
    """반례 — 시지에만 있던 글자는 시간을 모르면 '연·월·일지에는 없다'고만 말한다."""
    known = wg.wealth_growth_lines(_chart("1980-01-05"))[1]  # 丁丑일 乙巳시 — 巳가 시지에만
    assert "시지(말년" in known
    unknown = wg.wealth_growth_lines(_chart("1980-01-05", hour_unknown=True))[1]
    assert "연·월·일지에는 없다" in unknown and "출생 시간을 몰라" in unknown
    assert "원국 지지에는 없다" not in unknown


@pytest.mark.parametrize(("d", "god", "guarded"), [
    (_EXCESS, "정관", True),  # 관성 50% — 넘침
    (_YEAR, "상관", True),  # 식상 37% — 넘침
    (_BURDEN, "겁재", True),  # 寅(木)이 구신 — 부담 오행
    (_ABSENT, "상관", False),  # 3%·용신
    (_DINGSI, "겁재", False),  # 23%·한신
])
def test_guard_follows_excess_or_burden_role(texts, d: str, god: str, guarded: bool) -> None:
    """그 십성군이 35% 이상이거나 그 글자 오행이 기신·구신일 때만 guard 문장이 붙는다."""
    line = wg.wealth_growth_lines(_chart(d))[0]
    assert texts["gods"][god]["action"] in line
    assert (texts["gods"][god]["guard"] in line) is guarded


def test_vessel_lines_keep_classification_and_perspective_last() -> None:
    """재물 그릇 해설에 실리되 분류 줄은 맨 앞·관점 줄은 맨 끝 그대로다(분류 불변)."""
    r = _chart(_DINGSI)
    lines = wealth_vessel_lines(r)
    assert lines[0].startswith("재물 그릇 분류(원국 해설 — 판정 아님)")
    assert lines[-1] == _texts()["perspective"]
    assert lines[-3:-1] == wg.wealth_growth_lines(r)
    before = wealth_vessel(r)
    assert before is not None and before.quadrant in lines[0]


def test_flag_off_restores_previous_output(monkeypatch) -> None:
    """끄면 원국 줄·운 줄·대운 줄이 모두 사라져 종전 출력과 같다."""
    r = _chart(_CLEAN_DAEWOON)
    on = wealth_vessel_lines(r)
    growth = wg.wealth_growth_lines(r)
    assert len(growth) == 2 and wg.wealth_growth_daewoon_lines(r, 1977, 2077)
    monkeypatch.setattr(period_v2_config, "WEALTH_GROWTH_ENABLED", False)
    off = wealth_vessel_lines(r)
    assert off == [ln for ln in on if ln not in growth]
    assert not any(wg.STATIC_HEADER in ln for ln in off)
    assert wg.arrival_text(r, "己酉", "year") is None
    assert wg.wealth_growth_period_lines(r, {"2029": "己酉"}, ["2029"]) == []
    assert wg.wealth_growth_daewoon_lines(r, 1977, 2077) == []


# ── 운 줄 ────────────────────────────────────────────────────────────

# 壬 일간(酉 = 용신 金)의 운 기둥 — 라벨 → 간지. 2029 己酉 세운, 해마다 酉월, 酉일 하나.
_PILLARS = {
    "2026": "丙午", "2027": "丁未", "2028": "戊申", "2029": "己酉", "2030": "庚戌",
    "2026-09": "丁酉", "2027-09": "己酉", "2028-09": "辛酉", "2029-09": "癸酉", "2030-09": "乙酉",
    "2029-03": "丁卯", "2029-09-10": "乙酉", "2029-09-11": "丙戌",
}


@pytest.mark.parametrize(("ganji", "layer", "layer_ko"), [
    ("丁酉", "daewoon", "대운"), ("己酉", "year", "세운"), ("癸酉", "month", "월운"),
    ("乙酉", "day", "일운"),
])
def test_arrival_text_per_layer(texts, ganji: str, layer: str, layer_ko: str) -> None:
    """대운·세운·월운·일운 — 운 지지가 그 글자면 층에 맞는 문장과 행동 구가 붙는다."""
    text = wg.arrival_text(_chart(_CLEAN_DAEWOON), ganji, layer)
    assert text is not None and text.startswith(f"[{layer_ko} 지지 酉 = 정재 丁의 장생지]")
    assert texts["arrival"][layer] in text and texts["gods"]["정인"]["short"] in text
    assert texts["arrival"]["burden"] not in text  # 酉(金)이 용신


def test_arrival_only_when_luck_branch_is_the_growth_branch() -> None:
    """반례 — 지지가 다르면 없다. 천간으로 정재(丁)가 와도 없다. 층을 모르면 싣지 않는다."""
    r = _chart(_CLEAN_DAEWOON)
    assert wg.arrival_text(r, "庚戌", "year") is None
    assert wg.arrival_text(r, "丁未", "year") is None
    assert wg.arrival_text(r, "己酉", None) is None
    assert wg.layer_of_period("상반기") is None and wg.layer_of_period("2029-09") == "month"


def test_arrival_adds_burden_when_branch_element_is_unfavorable(texts) -> None:
    """乙 일간·寅(木)이 구신 — 도래 문장에 부담 문장이 붙는다(좋은 일로만 쓰지 않게)."""
    text = wg.arrival_text(_chart(_BURDEN), "壬寅", "year")
    assert text is not None and text.endswith(texts["arrival"]["burden"])


def test_period_block_scans_whole_scope_not_only_candidates() -> None:
    """기간 블록 — 후보가 아닌 해·달도 범위 안이면 싣는다. 층이 큰 것부터, 해당 없는 기간은 없다.

    2026-12-01 dry-run: '앞으로 10년 재물 흐름'에서 2029 己酉 세운·丁酉 대운이 사건 후보가 아니라
    빠졌다 — 후보 기간에만 붙이던 첫 배선의 결함.
    """
    r = _chart(_CLEAN_DAEWOON)
    block = wg.wealth_growth_period_lines(r, _PILLARS, ["2029", "2030"])
    assert block[0] == wg.PERIOD_HEADER
    heads = [ln.split(":")[0] for ln in block[1:]]
    assert heads == [
        "- 대운 丁酉(2027–2037, 50세–)", "- 2029 己酉", "- 2029-09 癸酉", "- 2030-09 乙酉",
    ]
    assert not any("2030 庚戌" in ln or "2029-03" in ln for ln in block)


def test_period_block_month_label_pulls_its_year_and_day_needs_own_label() -> None:
    """월 라벨은 그 해의 세운도 함께 본다. 일운은 라벨로 직접 들어온 날만 본다."""
    r = _chart(_CLEAN_DAEWOON)
    month_only = wg.wealth_growth_period_lines(r, _PILLARS, ["2029-03"], include_daewoon=False)
    assert [ln.split(":")[0] for ln in month_only[1:]] == ["- 2029 己酉", "- 2029-09 癸酉"]
    with_day = wg.wealth_growth_period_lines(
        r, _PILLARS, ["2029-09-10", "2029-09-11"], include_daewoon=False,
    )
    assert [ln.split(":")[0] for ln in with_day[1:]] == [
        "- 2029 己酉", "- 2029-09 癸酉", "- 2029-09-10 乙酉",
    ]


def test_period_block_caps_months_and_skips_duplicate_daewoon() -> None:
    """여러 해 질문 — 월운은 상한(3줄)까지만. 대운 줄을 다른 자리가 실었으면 되풀이하지 않는다."""
    r = _chart(_CLEAN_DAEWOON)
    years = [str(y) for y in range(2026, 2031)]
    block = wg.wealth_growth_period_lines(r, _PILLARS, years, include_daewoon=False)
    assert sum("[월운 지지" in ln for ln in block) == 3
    assert not any(ln.startswith("- 대운") for ln in block)
    assert sum("[세운 지지" in ln for ln in block) == 1


def test_period_block_empty_when_nothing_arrives() -> None:
    """반례 — 그 글자가 오는 기간이 없거나 범위가 비면 블록 자체가 없다(머리 줄도 없음)."""
    r = _chart(_CLEAN_DAEWOON)
    assert wg.wealth_growth_period_lines(r, {"2030": "庚戌"}, ["2030"], include_daewoon=False) == []
    assert wg.wealth_growth_period_lines(r, _PILLARS, []) == []
    assert wg.wealth_growth_period_lines(r, _PILLARS, ["상반기"]) == []


def test_wealth_period_block_stays_candidate_only_and_unchanged() -> None:
    """재물 운 결 블록(후보 기간 전용)에는 도래 줄을 섞지 않는다 — 기간 블록 한 곳에서만 싣는다."""
    block = wealth_period_block(_chart(_CLEAN_DAEWOON), [("2029", "己酉", None)])
    assert not any("장생지" in ln for ln in block)
    texts_ = wealth_period_texts(_chart(_CLEAN_DAEWOON), "己酉", None)
    assert not [x for x in texts_ if "장생지" in x]


def test_daewoon_lines_mark_start_of_settling_decade(texts) -> None:
    """대운 지지가 그 글자인 대운만 — '전성기가 시작되는 때' 문장. 겹치지 않는 창이면 없다."""
    r = _chart(_CLEAN_DAEWOON)
    lines = wg.wealth_growth_daewoon_lines(r, 2026, 2036)
    assert lines[0] == wg.DAEWOON_HEADER and len(lines) == 2
    assert lines[1].startswith("- 대운 丁酉(2027–2037, 50세–): [대운 지지 酉 = 정재 丁의 장생지]")
    assert texts["arrival"]["daewoon"] in lines[1]
    assert wg.wealth_growth_daewoon_lines(r, 1990, 2000) == []


# ── 채팅·리포트 배선 ─────────────────────────────────────────────────


def test_chat_prompt_carries_static_and_period_lines() -> None:
    """채팅 dry-run — 재물 질문 프롬프트에 원국 줄 1회와 기간 블록 1회(대운·세운·월운 줄)가 실린다.

    직업 질문에는 싣지 않는다(재물·총운 질문 범위).
    """
    from saju_api.services import chat_service

    birth = BirthInput(
        birth_date=date(1977, 3, 6), birth_time="10:00:00", birth_place_name="서울", gender="male",
    )
    today = date(2026, 12, 1)
    wealth = chat_service.chat(birth, "앞으로 10년 재물 흐름 알려줘", today=today, dry_run=True)
    text = wealth.prompt_preview or ""
    assert text.count(wg.STATIC_HEADER) == 1
    assert text.count(wg.PERIOD_HEADER) == 1
    assert text.count("- 대운 丁酉(2027–2037") == 1
    assert "[세운 지지 酉 = 정재 丁의 장생지]" in text
    assert "[월운 지지 酉 = 정재 丁의 장생지]" in text
    career = chat_service.chat(birth, "내년에 이직할 수 있을까?", today=today, dry_run=True)
    assert wg.STATIC_HEADER not in (career.prompt_preview or "")
    assert wg.PERIOD_HEADER not in (career.prompt_preview or "")


def test_report_services_wire_the_layer() -> None:
    """리포트 — 십년 페이지는 대운 줄을, 재물 섹션은 기간 블록을 기존 재물 줄 옆에 싣는다."""
    report = (Path(svc.__file__).resolve().parent / "report_service.py").read_text(encoding="utf-8")
    assert report.count("wealth_growth_daewoon_lines(self.result") == 1
    assert report.count("wealth_growth_period_lines(self.result, self._ganji_by_label") == 1


# ── 오늘의 운세 — 일간별 고정 팁 ──────────────────────────────────────


def test_daily_tip_per_day_stem_uses_screen_sentence(texts) -> None:
    """일간 10종 전부 화면 문장(해요체)이고, 겁재 일간(乙·丁)은 관계, 정관 일간은 평가를 말한다."""
    for stem in Stem:
        tip = wg.daily_wealth_tip(stem)
        assert tip == texts["gods"][wg.wealth_growth(stem).god]["daily"] and tip.endswith("요.")
    assert "관계" in wg.daily_wealth_tip(Stem("丁")) and "관계" in wg.daily_wealth_tip(Stem("乙"))
    assert "평가" in wg.daily_wealth_tip(Stem("丙"))
    assert wg.daily_wealth_tip(Stem("癸")) == wg.daily_wealth_tip(Stem("己"))  # 둘 다 상관


@pytest.fixture(scope="module")
def old_board() -> DailyFortuneBoard:
    """날짜 계약으로 만든 보드 — 운영(v2 채점)이 캐시에 넣는 보드와 같은 경로."""
    from saju_engines.daily_fortune_v2 import compute_board_v2

    d = date(2026, 12, 1)
    return compute_board_v2(v1.build_day_context(d), v1.load_daily_dicts_for(d))


def test_overlay_adds_stem_tips_without_touching_cards(old_board) -> None:
    """팁만 실리고 카드 60장·패널·버전은 그대로다. 플래그를 꺼도 화면 팁은 실린다."""
    assert old_board.stem_tips is None  # 엔진 보드에는 없다
    out = svc._with_stem_tips(old_board)
    assert out.fortunes == old_board.fortunes and out.content_version == old_board.content_version
    assert out.month_flow == old_board.month_flow and out.year_flow == old_board.year_flow
    assert out.stem_tips is not None
    assert [t.day_stem_ko for t in out.stem_tips] == [STEM_KO[s] for s in Stem]
    assert {t.day_stem_ko for t in out.stem_tips} == {f.day_stem_ko for f in out.fortunes}


def test_overlay_failure_keeps_board(old_board, monkeypatch) -> None:
    """팁 조립이 실패해도 오늘의 운세 응답은 보드 그대로 나간다."""

    def boom() -> tuple:
        raise RuntimeError("사전 없음")

    monkeypatch.setattr(svc, "_current_stem_tips", boom)
    assert svc._with_stem_tips(old_board) is old_board
