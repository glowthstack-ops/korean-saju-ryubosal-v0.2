"""글자 물상 층(2026-12-29) — 일간 × 상대 글자의 그림 이름 100칸(십간론).

일간이 연·월·시 천간과 네 지지의 본기를 만나 이루는 그림의 이름을 엔진이 판정한다(데굴님 "천간
글자 쌍 물상부터 진행해, 지지 본기까지 봐야해"). 운 글자가 일간과 만나 서는 칸과 원국 칸의 묶임은
층별(대운 → 세운 → 월운)로 따로 본다("운에 의해서 강화되고 해소되는 것도 반영되는거지?").
문구는 사전에서 고른다(점수·판정 불변).

반례가 있는 단언만 둔다.
"""

from __future__ import annotations

import copy
import json
from datetime import date, time
from pathlib import Path

import pytest

from saju_api.services import chat_service, report_service
from saju_api.services.manse_service import calculate, pattern_timeline
from saju_engines import period_v2_config
from saju_engines import stem_pair_image as S
from saju_engines.dictionaries import (
    StemPairImageFile,
    _lint_stem_pair_image,
    _structure_pattern_ids,
)
from saju_engines.pattern_transit import LuckGlyph, glyph_actions
from saju_engines.query_parser import parse_message
from saju_engines.structure_patterns import detect_structure_patterns
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.intent import Domain, QueryType
from saju_shared_types.manse_result import ManseV2Result

_DICT_DIR = Path(__file__).resolve().parents[2] / "dictionaries"
_DICT = _DICT_DIR / "interpretations" / "stem_pair_image.json"
_TODAY = date(2026, 12, 29)
_HEAD = "[글자 물상 — 엔진 판정(원국 전용·서술 전용)]"
_LUCK_HEAD = "[글자 물상 — 운에서 드는 글자(엔진 판정·서술 전용)]"
_FRAME = "[답의 틀 — 글자 물상을 물은 질문]"

# 庚申 丁亥 己亥 己巳(남) — 己 일간. 연간 庚·연지 申 본기 庚 = 전도형격, 월간 丁 = 주작입묘,
# 시간 己 = 복음연약(이상 천간에 드러남), 월지·일지 亥 본기 壬 = 기토탁임, 시지 巳 본기 丙 =
# 대지보조(이상 지지에 숨음). 데굴님이 壬辰 대운의 '경연상배 듦'을 틀렸다고 짚은 명식이다.
_BASE = BirthInput(
    birth_date=date(1980, 11, 22), birth_time=time(9, 40), birth_place_name="서울", gender="male",
)
# 丙子 乙未 丁巳 丙午 — 丁 일간에 丙이 천간에 떠 병화탈광(구조 패턴)이 선다 → 丁×丙 칸은 겹침.
_COVERED = BirthInput(
    birth_date=date(1996, 7, 19), birth_time=time(12, 30), birth_place_name="서울", gender="male",
)
# 丁丑 庚戌 乙酉 戊寅 — 乙 일간, 甲은 시지 寅의 본기에만 있어 등라계갑(구조 패턴)은 서지 않는다.
_MAIN_ONLY = BirthInput(
    birth_date=date(1997, 10, 10), birth_time=time(4, 30), birth_place_name="서울", gender="male",
)
_UNKNOWN_HOUR = BirthInput(
    birth_date=date(1980, 11, 22), birth_time=None, birth_place_name="서울", gender="male",
)


def _raw() -> dict:
    data: dict = json.loads(_DICT.read_text("utf-8"))
    return data


@pytest.fixture(scope="module")
def chart() -> ManseV2Result:
    return calculate(_BASE)


# ── 사전 ──────────────────────────────────────────────────────────────────────
def test_dictionary_passes_lint_and_covers_hundred_cells() -> None:
    file = StemPairImageFile.model_validate(_raw())
    assert _lint_stem_pair_image(file, _structure_pattern_ids(_DICT_DIR)) == []
    assert len({(it.day_stem, it.other) for it in file.items}) == 100
    # 방향이 있다 — 己 일간이 壬을 만나는 칸과 壬 일간이 己를 만나는 칸은 문장이 다르다.
    by = {(it.day_stem, it.other): it for it in file.items}
    assert by[("己", "壬")].name == by[("壬", "己")].name == "기토탁임"
    assert by[("己", "壬")].text != by[("壬", "己")].text
    assert by[("甲", "戊")].name == "독산고목" and by[("戊", "甲")].name == "거석압목"


@pytest.mark.parametrize(
    ("mutate", "needle"),
    [
        (lambda d: d["items"].pop(), "100칸"),  # pydantic 길이 검사
        (lambda d: d["items"][0].update(other="乙"), "100칸을 한 번씩"),
        (lambda d: d["items"][0].update(text="나무 둘이 숲을 이루어 좋은 모습이다."), "'좋은'"),
        (lambda d: d["items"][0].update(text="큰 나무 두 그루가 숲을 이룬다."), "모습이다"),
        (lambda d: d["items"][0].update(coveredBy="NO_SUCH_PATTERN"), "구조 패턴 사전에 없다"),
        (lambda d: d["items"][0].update(name="기토탁임"), "여러 칸에 쓰였다"),
        (lambda d: d.update(termMeaning="{name}({hanja}) {dayStem} {other} {text} 뜻"), "성립하지"),
        (lambda d: d["luckStatus"].pop("resolved"), "luckStatus"),
        (lambda d: d["tierLabel"].pop("hidden"), "tierLabel 은 exposed·hidden"),
        (lambda d: d["tierLabel"].update(hidden=d["tierLabel"]["exposed"]), "가를 수 없다"),
        (lambda d: d.update(luckHeader=d["luckHeader"] + " 운 지지의 본기도 본다."), "운은 천간만"),
    ],
)
def test_lint_rejects_broken_dictionaries(mutate, needle: str) -> None:
    data = copy.deepcopy(_raw())
    mutate(data)
    try:
        file = StemPairImageFile.model_validate(data)
    except Exception as exc:  # noqa: BLE001 — 모델 단계에서 막히는 경우(칸 수)
        assert "items" in str(exc)
        return
    errors = _lint_stem_pair_image(file, _structure_pattern_ids(_DICT_DIR))
    assert any(needle in e for e in errors), errors


# ── 원국 판정 ─────────────────────────────────────────────────────────────────
def test_facts_cover_stems_and_main_hidden_stems(chart: ManseV2Result) -> None:
    facts = S.stem_pair_facts(chart)
    assert [(f.name, f.other, f.ten_god) for f in facts] == [
        ("전도형격", "庚", "상관"), ("주작입묘", "丁", "편인"), ("복음연약", "己", "비견"),
        ("기토탁임", "壬", "정재"), ("대지보조", "丙", "정인"),
    ]
    by = {f.name: f for f in facts}
    # 천간과 지지 본기에 함께 있으면 한 칸에 자리를 모은다.
    assert by["전도형격"].place == "연간 庚 · 연지 申의 본기 庚"
    # 지지 본기에만 있는 글자도 한 칸이다(천간만 보면 빠진다) — 다만 '지지에 숨음'으로 갈라 적는다.
    assert by["기토탁임"].place == "월지 亥·일지 亥의 본기 壬"
    assert by["기토탁임"].line.startswith(
        "- 기토탁임(己土濁壬) — 월지 亥·일지 亥의 본기 壬(정재) · 지지에 숨음: "
    )
    assert by["전도형격"].line.startswith(
        "- 전도형격(顚倒刑格) — 연간 庚 · 연지 申의 본기 庚(상관) · 천간에 드러남: "
    )
    # 드러난 칸이 먼저, 숨은 칸이 뒤다.
    assert [f.exposed for f in facts] == [True, True, True, False, False]
    # 만세력 계산 결과에 같은 판정이 실린다.
    shown = calculate(_BASE).stem_pair_images or []
    assert [s.name for s in shown] == [f.name for f in facts]
    assert [(sp.pillar, sp.kind, sp.branch) for sp in shown[3].spots] == [
        ("month", "main", "亥"), ("day", "main", "亥"),
    ]
    assert [(s.exposed, s.tier_label) for s in shown] == [
        (True, "천간에 드러남")] * 3 + [(False, "지지에 숨음")] * 2


def test_storage_branch_main_stem_makes_no_cell() -> None:
    """창고 지지(辰·戌·丑·未)의 본기는 칸을 만들지 않는다 — 다른 오행을 품은 흙이다.

    丙子 乙未 丁巳 丙午: 월지 未의 본기 己(丁×己)는 칸이 없다. 같은 명식의 연지 子 본기 癸·시지 午
    본기 丁은 칸이 선다(창고 지지가 아니다).
    """
    covered = calculate(_COVERED)
    assert str(covered.pillars.month.branch) == "未"
    facts = S.stem_pair_facts(covered)
    assert "己" not in {f.other for f in facts}
    assert {f.other: f.place for f in facts if not f.exposed} == {
        "癸": "연지 子의 본기 癸", "丁": "시지 午의 본기 丁",
    }
    # 丁丑 庚戌 乙酉 戊寅: 연지 丑(己)·월지 戌(戊)의 본기는 세지 않고, 시간 戊는 천간이라 선다.
    main_only = calculate(_MAIN_ONLY)
    by = {f.other: f for f in S.stem_pair_facts(main_only)}
    assert "己" not in by and by["戊"].place == "시간 戊" and by["戊"].exposed


def test_cell_already_judged_by_structure_pattern_is_not_repeated() -> None:
    covered = calculate(_COVERED)
    assert "BYEONGHWA_TALGWANG" in {d.pattern_id for d in detect_structure_patterns(covered)}
    assert "항아분월" not in [f.name for f in S.stem_pair_facts(covered)]
    assert "항아분월" in [f.name for f in S.stem_pair_facts(covered, include_covered=True)]
    # 반례 — 같은 사전 칸(乙×甲)이라도 구조 패턴이 서지 않은 명식(甲이 본기에만)에는 싣는다.
    main_only = calculate(_MAIN_ONLY)
    assert "DEUNGRA_GYEGAP" not in {d.pattern_id for d in detect_structure_patterns(main_only)}
    by = {f.name: f for f in S.stem_pair_facts(main_only)}
    assert by["등라계갑"].place == "시지 寅의 본기 甲"
    # 물은 질문에는 '구조 패턴으로 판정되어 있다'는 안내 줄이 실린다(없다고 답하지 않게).
    block = S.stem_pair_block(covered, "general", ask=S.stem_pair_ask("나 항아분월이야?"))
    assert any("[구조 패턴]의 병화탈광" in ln for ln in block)
    assert not any("성립하지 않는다" in ln for ln in block)


def test_unknown_hour_reads_three_pillars_and_says_so() -> None:
    unknown = calculate(_UNKNOWN_HOUR)
    names = [f.name for f in S.stem_pair_facts(unknown)]
    assert "복음연약" not in names and "대지보조" not in names  # 시간·시지의 칸
    assert names == ["전도형격", "주작입묘", "기토탁임"]
    block = S.stem_pair_block(unknown, "general", all_groups=True)
    assert any(ln.startswith("시주 미상이라 시간·시지의 글자는 보지 않았다") for ln in block)
    # 반례 — 시주를 아는 명식의 블록에는 그 줄이 없다.
    known = S.stem_pair_block(calculate(_BASE), "general", all_groups=True)
    assert not any("시주 미상" in ln for ln in known)
    # 운 적용은 시주 미상이면 계산하지 않는다(구조 상태와 같은 정책).
    assert S.stem_pair_luck_states(unknown, [LuckGlyph("daewoon", "壬", "辰")]) == []


# ── 질문 표지·라우팅 ───────────────────────────────────────────────────────────
def test_ask_detects_names_and_generic_words() -> None:
    assert S.stem_pair_ask("내 사주에 기토탁임 있어?") == S.StemPairAsk(names=("기토탁임",))
    assert S.stem_pair_ask("己土濁壬이 뭐야") == S.StemPairAsk(names=("기토탁임",))
    assert S.stem_pair_ask("독산고목이랑 흑운차일 뜻 알려줘") == S.StemPairAsk(
        names=("독산고목", "흑운차일"),
    )
    assert S.stem_pair_ask("내 사주 물상 풀이해줘") == S.StemPairAsk(names=())
    # 반례 — 구조 패턴 이름으로 먼저 쓰이는 이름만 있는 질문, 무관한 질문은 받지 않는다.
    for q in ("토다금매가 뭐야?", "등라계갑이 뭐야?", "내년 재물운 어때?"):
        assert S.stem_pair_ask(q) is None, q


def test_parser_routes_name_questions_to_chart_reading() -> None:
    for q in ("내 사주에 기토탁임 있어?", "독산고목이 무슨 뜻이야?"):
        assert parse_message(q, _TODAY).intents[0].query_type is QueryType.CHART_ANALYSIS, q
    # 반례 — 분야·시점이 있는 질문은 그 분야 그대로다(블록만 덧붙는다).
    intent = parse_message("내년 재물운 어때?", _TODAY).intents[0]
    assert intent.domain is Domain.WEALTH and intent.query_type is not QueryType.CHART_ANALYSIS


# ── 원국 블록 ─────────────────────────────────────────────────────────────────
def test_block_follows_topic_and_shows_all_for_asked(chart: ManseV2Result) -> None:
    wealth = S.stem_pair_block(chart, "wealth")
    assert wealth[0].startswith(_HEAD)
    assert [ln[2:6] for ln in wealth if ln.startswith("- ")] == ["기토탁임"]
    career = [ln[2:6] for ln in S.stem_pair_block(chart, "career") if ln.startswith("- ")]
    assert career == ["전도형격"]  # 관성 글자는 없고 식상(庚)만 있다
    # 물은 질문 — 전체 칸 + 답의 틀, 이 명식에 없는 이름은 낱말 뜻 줄(성립하지 않는다 표지).
    asked = S.stem_pair_block(chart, "general", ask=S.stem_pair_ask("기토탁임이랑 독산고목 있어?"))
    assert len([ln for ln in asked if ln.startswith("- ") and "의 낱말 뜻(" not in ln]) == 5
    meaning = [ln for ln in asked if "의 낱말 뜻(" in ln]
    assert len(meaning) == 1 and meaning[0].startswith("- 독산고목(禿山孤木)의 낱말 뜻")
    assert "성립하지 않는다" in meaning[0] and "甲 일간이 戊" in meaning[0]
    assert asked[-1].startswith(_FRAME)
    # 반례 — 주제 십성이 정해지지 않는 분야·모르는 군 이름에는 블록이 없다.
    assert S.stem_pair_block(chart, "health") == []
    assert S.stem_pair_block(chart, None, groups=("없는군",)) == []


def test_lines_carry_no_verdict_marks() -> None:
    for it in _raw()["items"]:
        assert not any(w in it["text"] for w in ("길하", "흉하", "좋다", "나쁘")), it["name"]


# ── 운 적용 ───────────────────────────────────────────────────────────────────
def _states(chart: ManseV2Result, *stack: LuckGlyph) -> dict[str, tuple[str, bool, str]]:
    return {
        s.name: (s.status, s.operating, s.evidence)
        for s in S.stem_pair_luck_states(chart, list(stack), include_unchanged=True)
    }


def test_luck_layers_follow_structure_state_rules(chart: ManseV2Result) -> None:
    dw = LuckGlyph("daewoon", "壬", "辰")
    daewoon = _states(chart, dw)
    # 운 지지의 본기는 칸을 세우지 않는다 — 대운 辰의 본기 戊로 경연상배가 들지 않는다
    # (데굴님 지적: 원국에 戊가 없는 명식에 壬辰 대운이 왔다고 경연상배가 될 수 없다).
    assert "경연상배" not in daewoon
    # 대운 壬이 월간 丁과 합해(구조 상태와 같은 합 판정 — 合化 또는 합거) 주작입묘가 멈춘다.
    actions = {(a.kind, a.position): a for a in glyph_actions(chart, [dw])}
    stem_ding = actions[("stem", "month")]
    assert stem_ding.char == "丁" and (stem_ding.transformed or stem_ding.factor == 0.0)
    assert daewoon["주작입묘"] == ("resolved", False, "월간 丁")
    # 합으로 다른 오행이 된 운 글자(대운 壬)는 든 글자로 세지 않는다 — 기토탁임은 그대로다.
    assert actions[("stem", "luck")].transformed and daewoon["기토탁임"][0] == "unchanged"
    # 운 지지의 같은 글자(세운 辛亥의 亥 본기 壬)는 원국 칸에 보태지 않는다 — 든 칸은 운 천간 辛뿐.
    year_hae = _states(chart, dw, LuckGlyph("year", "辛", "亥"))
    assert year_hae["기토탁임"][0] == "unchanged"
    assert year_hae["습니오옥"] == ("new", True, "천간 辛")
    # 반례 — 운 천간으로 온 글자는 선다: 세운 戊申의 천간 戊로는 경연상배가 든다.
    assert _states(chart, dw, LuckGlyph("year", "戊", "申"))["경연상배"] == (
        "new", True, "천간 戊",
    )
    # 세운 丁未 — 대운에서 멈춘 원국 칸에 같은 글자가 와 '겹쳐 듦'(신규가 아니다: 원국 칸).
    year = _states(chart, dw, LuckGlyph("year", "丁", "未"))
    assert year["주작입묘"] == ("strengthened", True, "천간 丁")
    # 세운 지지 未의 본기 己는 세지 않는다(운 지지 + 창고 지지) — 복음연약은 그대로다.
    assert year["복음연약"][0] == "unchanged"
    # 월운 층은 '멈춤'을 쓰지 않는다 — 같은 壬이 월운으로 와 丁을 끌어가도 '약해짐'까지다.
    month = _states(chart, LuckGlyph("daewoon", "癸", "巳"), LuckGlyph("year", "丙", "午"),
                    LuckGlyph("month", "壬", "辰"))
    assert month["주작입묘"][0] in ("weakened", "unchanged")
    assert "resolved" not in {v[0] for v in month.values()}
    # 세운 甲子 — 운 천간 甲으로 목강토산이 들고, 운 지지 子는 칸을 세우지 않는다.
    after = _states(chart, dw, LuckGlyph("year", "甲", "子"))
    assert after["목강토산"] == ("new", True, "천간 甲") and "경연상배" not in after


def test_picture_brought_by_upper_luck_layer_weakens_when_tied_below(
    chart: ManseV2Result,
) -> None:
    """위 층 운 천간으로 든 칸도 아래 층 글자에 묶이면 적는다(표지 없이 비지 않는다).

    기준 명식 乙丑 대운 — 대운 천간 乙로 야초난생이 든다. 세운·월운에 辛이 오면 연간 庚과 대운 乙의
    합이 合化되어 그 그림이 서지 않는다. 세운 층은 '멈춤', 월운 층은 규칙(멈춤 없음)에 따라
    '약해짐'이고 근거는 대운 글자 자리다.
    """
    dw = LuckGlyph("daewoon", "乙", "丑")
    assert _states(chart, dw)["야초난생"] == ("new", True, "천간 乙")
    year = {s.name: s for s in S.stem_pair_luck_states(chart, [dw, LuckGlyph("year", "辛", "未")])}
    assert (year["야초난생"].status, year["야초난생"].evidence) == ("resolved", "대운 천간 乙")
    upper = [dw, LuckGlyph("year", "丙", "午")]
    stack = [*upper, LuckGlyph("month", "辛", "卯")]
    tied = [
        a for a in glyph_actions(chart, stack) if a.layer == "daewoon" and a.kind == "stem"
    ]
    assert tied and tied[0].transformed
    before = {s.name: s for s in S.stem_pair_luck_states(chart, upper, include_unchanged=True)}
    assert before["야초난생"].operating
    states = {s.name: s for s in S.stem_pair_luck_states(chart, stack)}
    assert states["야초난생"].status == "weakened"
    assert states["야초난생"].evidence == "대운 천간 乙"
    assert not states["야초난생"].natal
    # 묶이지 않는 달에는 변동 없음이라 줄에 나오지 않는다.
    calm = [*upper, LuckGlyph("month", "戊", "戌")]
    assert "야초난생" not in {s.name for s in S.stem_pair_luck_states(chart, calm)}


def test_luck_lines_keep_layer_order_and_caps(chart: ManseV2Result) -> None:
    lines = S.stem_pair_luck_lines(
        chart, daewoon_by_year={2027: "壬辰", 2028: "壬辰"},
        sewoon_by_year={2027: "丁未", 2028: "戊申"}, month_ganji={"2027-03": "癸卯"},
        labels=["2027", "2027-03"],
    )
    assert lines[0].startswith(_LUCK_HEAD) and lines[-1].startswith("사용 규칙: ①층의 크기를")
    body = [ln for ln in lines[1:-1] if not ln.startswith("- ")]
    assert [ln.split("(")[0] for ln in body] == [
        "대운 壬辰", "세운 丁未 2027년", "월운 2027-03 癸卯",
    ]
    assert body[0] == "대운 壬辰(원국 대비): 주작입묘 멈춤(월간 丁)"  # 경연상배 없음
    assert body[1] == "세운 丁未 2027년(대운 대비): 주작입묘 겹쳐 듦(천간 丁)"
    assert "지지" not in body[1] and "경연상배" not in "\n".join(lines)
    # 운 줄에 나온 이름마다 뜻 줄이 한 번씩 붙는다.
    legend = [ln for ln in lines if ln.startswith("- ")]
    assert sum(ln.startswith("- 주작입묘(朱雀入墓) = 己 일간이 丁") for ln in legend) == 1
    # 주제 군을 주면 그 군의 칸만 — 2027-03 월운 癸卯의 천간 癸(편재)로 옥토위생이 들고, 원국의
    # 기토탁임(정재)이 묶인다. 인성(丁)·식상 칸은 빠진다.
    wealth = "\n".join(S.stem_pair_luck_lines(
        chart, daewoon_by_year={2027: "壬辰"}, sewoon_by_year={2027: "丁未"},
        month_ganji={"2027-03": "癸卯"}, labels=["2027-03"], groups=("재성",),
    ))
    assert (
        "월운 2027-03 癸卯(세운 대비): 옥토위생 듦(천간 癸) · "
        "기토탁임 약해짐(월지 亥·일지 亥의 본기 壬)"
    ) in wealth
    assert "주작입묘" not in wealth
    # 반례 — 운 지지에만 그 군의 글자가 있는 해(세운 辛亥의 亥 본기 壬)는 재성 줄이 없다.
    assert S.stem_pair_luck_lines(
        chart, daewoon_by_year={2031: "壬辰"}, sewoon_by_year={2031: "辛亥"}, month_ganji={},
        labels=["2031"], groups=("재성",),
    ) == []
    # 세운 상한 0(대운별 페이지) — 대운 줄만.
    decade = S.stem_pair_luck_lines(
        chart, daewoon_by_year={2027: "壬辰", 2028: "壬辰"},
        sewoon_by_year={2027: "丁未", 2028: "戊申"}, month_ganji={}, labels=["2027", "2028"],
        max_years=0,
    )
    assert [ln.split("(")[0] for ln in decade[1:-1] if not ln.startswith("- ")] == ["대운 壬辰"]
    # 반례 — 시주 미상·라벨 없음이면 빈 목록.
    assert S.stem_pair_luck_lines(
        calculate(_UNKNOWN_HOUR), daewoon_by_year={2027: "壬辰"}, sewoon_by_year={2027: "丁未"},
        month_ganji={}, labels=["2027"],
    ) == []
    assert S.stem_pair_luck_lines(
        chart, daewoon_by_year={}, sewoon_by_year={}, month_ganji={}, labels=[],
    ) == []


def test_timeline_carries_stem_pair_rows() -> None:
    tl = pattern_timeline(_BASE, 2027)
    rows = {r.name_ko: r for r in tl.stem_pair_rows}
    assert rows["기토탁임"].natal_established
    # 대운 壬辰의 지지 본기 戊로는 경연상배가 들지 않는다 — 대운·세운 칸은 비고, 그 해 월운 천간이
    # 戊인 달에만 '듦'(근거 = 천간 戊)이다.
    hard = rows["경연상배"]
    assert not hard.natal_established and hard.daewoon is None and hard.year is None
    brought = [c for c in hard.months if c is not None and c.status == "new"]
    assert brought and all(c.legs == "천간 戊" for c in brought)
    assert rows["주작입묘"].daewoon is not None and rows["주작입묘"].daewoon.status == "resolved"
    assert rows["주작입묘"].year is not None and rows["주작입묘"].year.label == "겹쳐 듦"
    assert all(len(r.months) == 12 for r in tl.stem_pair_rows)
    # 월 칸에는 '멈춤'이 없다.
    month_cells = [c for r in tl.stem_pair_rows for c in r.months if c is not None]
    assert month_cells and not any(c.status == "resolved" for c in month_cells)
    # 반례 — 시주 미상이면 행이 없다.
    assert pattern_timeline(_UNKNOWN_HOUR, 2027).stem_pair_rows == []


# ── 채팅 배선 ──────────────────────────────────────────────────────────────────
def _preview(birth: BirthInput, question: str) -> str:
    return chat_service.chat(birth, question, _TODAY, dry_run=True).prompt_preview or ""


def test_chat_carries_asked_block_and_topic_block(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(period_v2_config, "QUESTION_FRAME_SHADOW", False, raising=False)
    asked = _preview(_BASE, "내 사주에 기토탁임 있어?")
    assert asked.count(_HEAD) == 1 and _FRAME in asked
    assert "- 기토탁임(己土濁壬) — 월지 亥·일지 亥의 본기 壬(정재) · 지지에 숨음:" in asked
    assert "- 주작입묘(朱雀入墓)" in asked  # 물은 질문에는 전체 칸
    absent = _preview(_BASE, "내 사주에 독산고목 있어?")
    assert "- 독산고목(禿山孤木)의 낱말 뜻(이 명식에는 성립하지 않는다" in absent
    wealth = _preview(_BASE, "내년 재물운 어때?")
    assert wealth.count(_HEAD) == 1 and "- 기토탁임(己土濁壬)" in wealth
    assert "- 주작입묘(朱雀入墓) — 월간" not in wealth and _FRAME not in wealth
    # 시점이 있는 질문에는 운 줄이 실린다 — 종합 질문은 전체 칸, 주제 질문은 그 주제 십성의 칸만.
    general = _preview(_BASE, "내년 운세 어때?")
    assert general.count(_LUCK_HEAD) == 1
    assert "대운 壬辰(원국 대비): 주작입묘 멈춤(월간 丁)" in general
    # 운 지지의 본기로는 칸이 들지 않는다 — 壬辰 대운에 경연상배가 나오지 않는다(데굴님 지적 사례).
    assert "경연상배" not in general and "지지 辰의 본기" not in general
    wealth_2032 = _preview(_BASE, "2032년 재물운 어때?")
    luck = wealth_2032[wealth_2032.index(_LUCK_HEAD):]
    luck = luck[: luck.index("사용 규칙")]
    assert "세운 壬子 2032년(대운 대비): 기토탁임 겹쳐 듦(천간 壬)" in luck
    assert "전도형격" not in luck  # 식상 칸은 재물 질문에 싣지 않는다
    # 원국 블록은 드러남·숨음을 갈라 적는다.
    assert "본기 壬(정재) · 지지에 숨음:" in wealth
    # 반례 — 그 주제 십성의 칸에 변화가 없는 해(2027)에는 운 줄이 없다.
    assert _LUCK_HEAD not in wealth
    # 반례 — 시점이 없는 원국 질문에는 운 줄이 없다.
    assert _LUCK_HEAD not in asked
    # 끄면 실리지 않는다.
    monkeypatch.setattr(period_v2_config, "STEM_PAIR_IMAGE_LAYER_ENABLED", False)
    off = _preview(_BASE, "내년 운세 어때?")
    assert _HEAD not in off and _LUCK_HEAD not in off


# ── 리포트 배선 ────────────────────────────────────────────────────────────────
def _bodies(birth: BirthInput, product: str, topic: str | None) -> dict[str, str]:
    from saju_shared_types.intent import SubjectKind, SubjectRef
    from saju_shared_types.report import ReportPeriod, ReportSpec

    spec = ReportSpec(
        product_code=product,
        subjects=[SubjectRef(kind=SubjectKind.SELF, label="본인")],
        topic=topic, period=ReportPeriod(start="2026-12-01", end="2031-12-31"),
    )
    return {c.section_id: c.body_prompt for c in report_service.plan_report(birth, spec, _TODAY)}


def _sections(bodies: dict[str, str], needle: str) -> list[str]:
    return sorted(sid for sid, body in bodies.items() if needle in body)


def test_theme_report_carries_natal_block_in_trait_section_and_luck_lines_in_period_sections(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    wealth = _bodies(_BASE, "RPT_FOCUS", "wealth")
    assert _sections(wealth, _HEAD) == ["W-02"]
    assert "- 기토탁임(己土濁壬)" in wealth["W-02"] and "주작입묘" not in wealth["W-02"]
    luck_sections = _sections(wealth, _LUCK_HEAD)
    assert luck_sections and "W-02" not in luck_sections  # 원국 전용 섹션에는 운 줄이 없다
    assert all(wealth[sid].count(_LUCK_HEAD) == 1 for sid in luck_sections)
    # 끄면 어느 섹션에도 없다.
    monkeypatch.setattr(period_v2_config, "STEM_PAIR_IMAGE_LAYER_ENABLED", False)
    off = _bodies(_BASE, "RPT_FOCUS", "wealth")
    assert _sections(off, _HEAD) == [] and _sections(off, _LUCK_HEAD) == []


def test_full_report_decade_pages_carry_daewoon_line_only() -> None:
    bodies = _bodies(_BASE, "RPT_FULL", None)
    assert "F-06c" in _sections(bodies, _HEAD)
    decade = [sid for sid in _sections(bodies, _LUCK_HEAD) if sid.startswith("F-14-D")]
    assert decade
    for sid in decade:
        block = bodies[sid][bodies[sid].index(_LUCK_HEAD):]
        block = block[: block.index("사용 규칙: ①층의 크기를")]
        assert "\n대운 " in block and "\n세운 " not in block, sid
