"""두 사람 교차 작용표 회귀 고정 (2026-12-22 데굴님 승인).

대조 문서: doc/v2_2/EXTERNAL_TEXT_GAP_CHOI_SERIES_20261203.md §16. 작용 판정(천간 합·충·극, 지지
육합·충·원진·귀문·형·파, 육합의 겹침)·같은 자리와 다른 자리·극의 방향·둘이 모여 갖춰진 삼합과
삼형·천을귀인 교차·같은 자리 건수 줄·블록 렌더·두 사람 구조 질문의 감지와 파서 분류·물은 작용
판정 줄·두 사람 사이 한마디의 새 조건·사전 검사·채팅과 리포트 배선·플래그 OFF 동작을 함께
고정한다.

픽스처는 모두 가상 생년월일이다. 조건이 성립하는 쌍은 무작위 가상 명식에서 훑어 잡았다.
"""

from __future__ import annotations

import json
from datetime import date, time
from pathlib import Path
from types import SimpleNamespace

import pytest

from saju_api.services import chat_service, report_service
from saju_api.services.manse_service import calculate
from saju_engines import pair_bank as pb
from saju_engines import pair_cross as pc
from saju_engines import period_v2_config
from saju_engines.compatibility_engine import analyze_compatibility, compatibility_lines
from saju_engines.context_reducer import build_birth_summary
from saju_engines.dictionaries import (
    PairBankFile,
    PairCrossTextFile,
    _lint_pair_bank,
    _lint_pair_cross_text,
)
from saju_engines.query_parser import is_pair_question, parse_message
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.enums import Branch, Stem
from saju_shared_types.intent import Domain, QueryType
from saju_shared_types.manse_result import ManseV2Result
from saju_shared_types.pair_cross import CrossKind, PairCrossTable

_INTERP = Path(__file__).resolve().parents[2] / "dictionaries" / "interpretations"
_TODAY = date(2026, 12, 22)

# 가상 명식 쌍(본인, 상대) — 주석은 네 기둥(연 월 일 시).
# 癸卯 癸亥 丁丑 癸卯 | 己未 戊辰 壬戌 丁未
_HAP = ("1963-11-30 05:42 female", "1979-04-25 14:20 male")
# 癸未 戊午 庚午 乙酉 | 丙辰 丁酉 甲子 戊辰
_CLASH = ("2003-06-26 19:03 male", "1976-09-09 09:07 male")
# 己酉 丁丑 壬子 戊申 | 壬戌 乙巳 戊申 丁巳
_CTRL = ("1970-02-01 15:50 female", "1982-05-25 10:16 female")
# 庚申 戊子 戊午 辛酉 | 辛巳 庚子 辛未 戊戌
_SIX = ("1980-12-11 18:51 male", "2002-01-03 19:48 female")
# 乙亥 甲申 己丑 甲子 | 丁卯 辛亥 戊辰 丙辰
_BREAK = ("1995-08-25 23:47 female", "1987-11-15 08:44 female")
# 丙辰 戊戌 戊申 乙卯 | 乙亥 庚辰 癸巳 癸亥
_OVERLAP = ("1976-10-23 06:21 male", "1995-05-02 22:49 male")
# 癸丑 戊午 壬寅 甲辰 | 丁巳 壬子 戊午 壬戌
_BOTH_CENTER = ("1973-07-05 08:21 male", "1977-12-27 21:26 male")
# 癸未 癸亥 己亥 丁卯 | 壬午 丙午 辛亥 辛卯
_ONE_SIDE = ("2003-11-22 06:29 female", "2002-06-12 06:01 male")
# 庚戌 乙酉 辛酉 戊戌 | 丙午 癸巳 己巳 丙寅
_NONE = ("1970-10-08 20:53 male", "1966-05-10 04:20 female")
# 癸亥 乙卯 辛酉 辛卯 | 辛巳 丙申 戊申 庚申
_MID = ("1983-04-03 06:31 female", "2001-08-13 15:53 female")
# 庚午 己卯 己卯 戊辰 | 壬申 戊申 己巳 辛未
_NOBLE = ("1990-03-15 09:30 female", "1992-08-21 14:10 male")


def _birth(spec: str) -> BirthInput:
    """'YYYY-MM-DD HH:MM gender' → 출생 입력. 시각이 'x' 면 출생시간 미상."""
    d, t, g = spec.split()
    return BirthInput(
        birth_date=date.fromisoformat(d),
        birth_time=None if t == "x" else time.fromisoformat(t),
        birth_place_name="서울", gender=g,
    )


def _result(spec: str) -> ManseV2Result:
    return calculate(_birth(spec).model_copy(update={"reference_date": _TODAY}))


def _table(pair: tuple[str, str], b_label: str = "상대") -> PairCrossTable:
    table = pc.analyze_pair_cross(_result(pair[0]), _result(pair[1]), b_label=b_label)
    assert table is not None
    return table


def _block(pair: tuple[str, str], b_label: str = "상대") -> str:
    return "\n".join(pc.pair_cross_lines(_table(pair, b_label)))


# ── ① 작용 판정 — 엔진 표 그대로 ────────────────────────────────────────────


@pytest.mark.parametrize(
    ("a", "b", "expected"),
    [
        ("乙", "庚", (CrossKind.STEM_HAP, None)),
        ("甲", "庚", (CrossKind.STEM_CLASH, None)),
        ("乙", "己", (CrossKind.STEM_CTRL, "a")),   # 木 극 土 — 앞 글자가 극하는 쪽
        ("己", "乙", (CrossKind.STEM_CTRL, "b")),
        ("壬", "戊", (CrossKind.STEM_CTRL, "b")),   # 戊癸 합·丙壬 충이 아닌 土 극 水
        ("甲", "乙", None),                         # 같은 오행
        ("甲", "甲", None),
        ("甲", "丙", None),                         # 생(生)은 싣지 않는다
    ],
)
def test_stem_cross_kind(a: str, b: str, expected: object) -> None:
    """천간은 합 > 충 > 극 순서로 하나만 — 극은 방향이 있다."""
    assert pc.stem_cross_kind(Stem(a), Stem(b)) == expected


@pytest.mark.parametrize(
    ("a", "b", "expected"),
    [
        ("子", "丑", [(CrossKind.BRANCH_SIX, False)]),
        # 육합 쌍에 함께 걸린 형·파는 겹침으로만 적는다(합 체계 P0 관례).
        ("巳", "申", [
            (CrossKind.BRANCH_SIX, False), (CrossKind.BRANCH_PUNISH, True),
            (CrossKind.BRANCH_BREAK, True),
        ]),
        ("寅", "亥", [(CrossKind.BRANCH_SIX, False), (CrossKind.BRANCH_BREAK, True)]),
        ("丑", "午", [(CrossKind.BRANCH_WONJIN, False), (CrossKind.BRANCH_GWIMUN, False)]),
        # 엔진 신살 표에서 子未는 원진만이다(귀문 아님).
        ("子", "未", [(CrossKind.BRANCH_WONJIN, False)]),
        ("寅", "申", [(CrossKind.BRANCH_CLASH, False), (CrossKind.BRANCH_PUNISH, False)]),
        ("子", "卯", [(CrossKind.BRANCH_PUNISH, False)]),
        ("丑", "辰", [(CrossKind.BRANCH_BREAK, False)]),
        ("辰", "辰", []),   # 자형은 싣지 않는다
        ("子", "申", []),   # 반합은 표의 행이 아니다(삼합은 세 글자가 모였을 때만)
        ("子", "未", [(CrossKind.BRANCH_WONJIN, False)]),
    ],
)
def test_branch_cross_kinds(a: str, b: str, expected: list) -> None:
    assert pc.branch_cross_kinds(Branch(a), Branch(b)) == expected
    assert pc.branch_cross_kinds(Branch(b), Branch(a)) == expected


def test_harm_is_not_a_cross_kind() -> None:
    """해(害)는 싣지 않는다 — 종류 목록 9종 고정."""
    assert [k.value for k in CrossKind] == [
        "stem_hap", "stem_clash", "stem_ctrl", "branch_six", "branch_clash", "branch_wonjin",
        "branch_gwimun", "branch_punish", "branch_break",
    ]
    assert pc.branch_cross_kinds(Branch("卯"), Branch("辰")) == []   # 卯辰 해


# ── ② 같은 자리·다른 자리 ────────────────────────────────────────────────────


def test_same_and_other_positions_are_split() -> None:
    table = _table(_HAP)
    assert all(r.same_position and r.a_pos == r.b_pos for r in table.same)
    assert table.other and all(not r.same_position and r.a_pos != r.b_pos for r in table.other)
    same = {(r.a_pos, r.kind, r.a_glyph + r.b_glyph) for r in table.same}
    assert ("day", CrossKind.STEM_HAP, "丁壬") in same
    assert ("month", CrossKind.STEM_HAP, "癸戊") in same
    assert ("month", CrossKind.BRANCH_WONJIN, "亥辰") in same
    assert ("month", CrossKind.BRANCH_GWIMUN, "亥辰") in same
    assert ("hour", CrossKind.STEM_CLASH, "癸丁") in same
    assert ("day", CrossKind.BRANCH_PUNISH, "丑戌") in same
    year_ctrl = next(r for r in table.same if r.a_pos == "year" and r.kind is CrossKind.STEM_CTRL)
    assert (year_ctrl.a_glyph, year_ctrl.b_glyph, year_ctrl.controller) == ("癸", "己", "b")
    assert table.full_pillars and table.positions == ["year", "month", "day", "hour"]


def test_core_count_is_per_glyph_pair() -> None:
    """같은 자리 건수는 글자 쌍(자리 × 천간/지지) 단위 — 극·파·육합의 겹침은 세지 않는다.

    한 글자 쌍에 원진·귀문이 함께 걸려도 한 곳이다(종류마다 세면 행 수와 건수가 어긋난다).
    """
    # 월간 합·일간 합·시간 충·월지 원진+귀문·일지 형 = 5곳(연간 극 제외).
    assert _table(_HAP).core_same_count == 5
    assert _table(_BREAK).core_same_count == 0  # 극 1·파 1 뿐
    # 연지 충 + 월지·시지의 卯申 원진+귀문 = 3곳(종류로 세면 5).
    mid = _table(_MID)
    assert sum(1 for r in mid.same if r.kind in pc.CORE_KINDS) == 5
    assert mid.core_same_count == 3
    overlap = _table(_OVERLAP)
    day_branch = [r for r in overlap.same if r.a_pos == "day" and r.a_glyph == "申"]
    assert [(r.kind, r.overlap) for r in day_branch] == [
        (CrossKind.BRANCH_SIX, False), (CrossKind.BRANCH_PUNISH, True),
        (CrossKind.BRANCH_BREAK, True),
    ]
    assert overlap.core_same_count == 4         # 연지 원진+귀문·월지 충·일간 합·일지 육합


def test_hour_unknown_drops_hour_and_count_line() -> None:
    a = _result("1970-10-08 x male")
    b = _result(_NONE[1])
    table = pc.analyze_pair_cross(a, b)
    assert table is not None and not table.full_pillars
    assert table.positions == ["year", "month", "day"]
    assert all(r.a_pos != "hour" for r in (*table.same, *table.other))
    text = "\n".join(pc.pair_cross_lines(table))
    assert "출생시간을 모르는 쪽이 있어 시주는 비교하지 않았다" in text
    assert "같은 자리 작용 건수" not in text     # 네 기둥이 다 있을 때만 싣는다
    assert "시주=" not in text
    assert pc.analyze_pair_cross(None, b) is None


# ── ③ 블록 렌더 ─────────────────────────────────────────────────────────────


def test_block_rows_gloss_and_other_counts() -> None:
    text = _block(_HAP, "남편")
    lines = text.splitlines()
    assert lines[0] == pc.PAIR_CROSS_HEADER and lines[1] == pc.PAIR_CROSS_RULE
    assert lines[2].startswith("자리 범례(") and "월주=" in lines[2] and "시주=" in lines[2]
    assert "- 일주 천간: 본인 丁 · 남편 壬 — 천간합" in lines
    assert "- 월주 지지: 본인 亥 · 남편 辰 — 원진·귀문" in lines
    assert (
        "- 연주 천간: 본인 癸 · 남편 己 — 천간극(남편 쪽 己이 본인 쪽 癸을 극 — 얻어 가는 쪽 남편, "
        "내주는 쪽 본인)"
    ) in lines
    # 결 풀이는 위에 나타난 작용만 — 이 쌍의 같은 자리에는 육합·지지충·파가 없다.
    gloss = lines[lines.index("결 풀이(위에 나타난 작용만):") + 1:]
    heads = [ln.split(":")[0] for ln in gloss if ln.startswith("- ") and ln[2:5] in (
        "천간합", "천간충", "천간극",
    ) or ln.startswith(("- 육합:", "- 지지충:", "- 원진:", "- 귀문:", "- 형:", "- 파:"))]
    assert heads == ["- 천간합", "- 천간충", "- 천간극", "- 원진", "- 귀문", "- 형"]
    other = next(ln for ln in lines if ln.startswith("다른 자리끼리의 작용"))
    assert other.startswith("다른 자리끼리의 작용(약한 연결 — 건수만): ")


def test_block_marks_overlap_on_six_pair() -> None:
    text = _block(_OVERLAP)
    assert "- 일주 지지: 본인 申 · 상대 巳 — 육합(형·파 겹침)" in text
    gloss = text.split("결 풀이(위에 나타난 작용만):")[1]
    assert "\n- 육합: " in gloss
    assert "\n- 형: " not in gloss and "\n- 파: " not in gloss   # 겹침은 따로 풀지 않는다


def test_block_without_same_position_core() -> None:
    text = _block(_NONE)
    assert "같은 자리 작용:\n- 연주 천간: 본인 庚 · 상대 丙 — 천간극" in text
    assert "- 같은 자리 작용 건수: 같은 자리에서 맞물리는 합·충·육합·원진·귀문·형이 없다" in text


def test_ctrl_direction_balance_lines() -> None:
    texts = pc._texts()
    mutual = _block(_CTRL)          # 연주는 본인이, 일주는 상대가 극한다
    assert f"- 극의 방향: {texts['ctrl_balance_mutual']}" in mutual
    one_sided = _block(_CLASH)      # 연주·시주 모두 본인이 극한다
    assert (
        "- 극의 방향: 같은 자리의 극이 한 방향으로만 있다 — 본인 쪽이 얻어 가고 상대 쪽이 내준다."
    ) in one_sided
    assert "극의 방향" not in _block(_NONE)   # 한 건뿐이면 균형 줄을 만들지 않는다


def test_count_line_only_at_both_ends() -> None:
    assert _table(_OVERLAP).core_same_count == pc.SAME_COUNT_MANY == 4
    head = "- 같은 자리 작용 건수: 여덟 자리 가운데 "
    assert f"{head}4곳에서 같은 자리끼리 맞물린다" in _block(_OVERLAP)
    assert f"{head}5곳에서 같은 자리끼리 맞물린다" in _block(_HAP)
    for pair in (_SIX, _NOBLE, _CLASH, _MID):   # 1~3곳 구간에는 아무 말도 만들지 않는다
        assert 0 < _table(pair).core_same_count < pc.SAME_COUNT_MANY
        assert "같은 자리 작용 건수" not in _block(pair)


# ── ④ 둘이 모여 갖춰진 삼합·삼형, 천을귀인 교차 ─────────────────────────────


def test_joint_trine_names_center_and_felt_side() -> None:
    table = _table(_HAP, "남편")
    (trine,) = table.trines
    assert (trine.name, trine.element, trine.center, trine.mode) == ("亥卯未", "木", "卯", "joint")
    assert (trine.a_glyphs, trine.b_glyphs) == (["亥", "卯"], ["未"])
    assert trine.center_holders == ["a"] and trine.felt_more == "b"
    text = "\n".join(pc.pair_cross_lines(table))
    assert (
        "- 삼합 亥卯未(木) — 둘이 모여 갖춰짐: 본인 亥·卯 + 남편 未. 가운데 글자 卯 보유: 본인."
    ) in text
    texts = pc._texts()
    assert f"  · {texts['trine_center_myo']}" in text
    assert "  · 남편 쪽에는 이 삼합의 가운데 글자가 없었다 — 체감이 큰 쪽이다." in text
    assert "  · 본인 쪽에는 가운데 글자가 이미 있었다" in text
    assert text.count(texts["trine_note"]) == 1


def test_joint_trine_when_both_hold_center() -> None:
    (trine,) = _table(_BOTH_CENTER).trines
    assert trine.name == "寅午戌" and trine.center_holders == ["a", "b"]
    assert trine.felt_more is None
    text = _block(_BOTH_CENTER)
    assert "  · 두 사람 양쪽에는 가운데 글자가 이미 있었다" in text
    assert "가운데 글자가 없었다" not in text


def test_one_side_complete_trine_direction() -> None:
    (trine,) = _table(_ONE_SIDE).trines
    assert (trine.name, trine.mode, trine.whole_side, trine.felt_more) == (
        "亥卯未", "one_side", "a", "b",
    )
    text = _block(_ONE_SIDE)
    assert "- 삼합 亥卯未(木) — 본인 혼자 이미 갖춤: 본인 亥·卯·未 · 상대 亥·卯." in text
    assert "본인 쪽에는 이 삼합 세 글자가 혼자서 이미 다 있다" in text
    assert "혼자서는 갖추지 못한 상대 쪽이 끌리고 체감한다" in text


def test_trine_needs_all_three_glyphs() -> None:
    """두 글자만 모인 반합은 삼합 줄을 만들지 않는다."""
    assert _table(_CLASH).trines == [] and _table(_MID).trines == []
    assert "삼합 " not in _block(_MID)
    half = pc._trines({Branch("申")}, {Branch("子")})
    assert half == []
    full_both = pc._trines(
        {Branch("申"), Branch("子"), Branch("辰")}, {Branch("申"), Branch("子"), Branch("辰")},
    )
    assert full_both == []   # 둘 다 혼자 갖췄으면 서로에게서 얻는 것이 없다


def test_triple_punishment_needs_both_sides() -> None:
    table = _table(_HAP)
    (tp,) = table.triple_punishments
    assert (tp.name, tp.a_glyphs, tp.b_glyphs) == ("丑戌未", ["丑"], ["戌", "未"])
    text = "\n".join(pc.pair_cross_lines(table))
    assert "- 삼형 丑戌未 — 둘이 모여 갖춰짐: 본인 丑 + 상대 戌·未." in text
    assert "두 사람의 글자를 모으면 삼형(丑戌未)이 갖춰진다" in text
    whole = {Branch("丑"), Branch("戌"), Branch("未")}
    assert pc._triple_punishments(whole, {Branch("丑")}) == []      # 한쪽이 혼자 갖춤
    assert pc._triple_punishments({Branch("丑")}, {Branch("戌")}) == []  # 두 글자뿐


def test_noble_cross_direction_and_positions() -> None:
    table = _table(_NOBLE, "남편")
    (noble,) = table.nobles
    assert (noble.owner, noble.day_stem) == ("a", "己")
    assert (noble.holder_positions, noble.holder_glyphs) == (["year", "month"], ["申", "申"])
    text = "\n".join(pc.pair_cross_lines(table))
    assert (
        "- 천을귀인 교차(보조): 본인 쪽 일간 己의 천을귀인 글자가 남편 쪽 연지 申·월지 申에 있다"
    ) in text
    assert "도움을 받는다고 정해 말하지 않는다" in text
    both = _table(_SIX)   # 戊 → 未, 辛 → 午 — 두 방향 모두
    assert [(n.owner, n.day_stem, n.holder_glyphs) for n in both.nobles] == [
        ("a", "戊", ["未"]), ("b", "辛", ["午"]),
    ]
    assert _table(_ONE_SIDE).nobles == [] and "천을귀인" not in _block(_ONE_SIDE)


# ── ⑤ 두 사람 구조 질문 — 감지 ──────────────────────────────────────────────


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("남편이랑 합충이 하나도 없는데 어떻게 만났을까요?", ("합", "충")),
        ("우리 둘 사주에 삼합이 되나요?", ("삼합",)),
        ("엄마와 저는 극이라서 힘들어요.", ("극",)),
        ("자식이 부모를 극하고 충하면 힘들게 하는 건가요?", ("충", "극")),
        ("남편이랑 천간합이 있나요? 지지충은요?", ("천간합", "지지충")),
        ("둘이 원진이랑 귀문이 있다는데요", ("원진", "귀문")),
        ("이 사람이 저한테 귀인인가요?", ("귀인",)),
        ("삼합 말고 다른 합은 없나요?", ("삼합", "합")),
        # 홑글자가 다른 낱말의 일부인 경우는 잡지 않는다.
        ("남편이 올해 합격할 수 있을까요?", ()),
        ("궁합이 좋은가요? 종합적으로 봐 주세요", ()),
        ("충분히 쉬면 극복할 수 있을까요", ()),
        ("엄마랑 극도로 사이가 나빠요", ()),
    ],
)
def test_asked_structures(question: str, expected: tuple[str, ...]) -> None:
    assert pc.asked_structures(question) == expected


@pytest.mark.parametrize(
    "question",
    [
        "남편이랑 합충이 하나도 없는데 어떻게 만났을까요?",
        "엄마와 저는 극이라서 힘들어요. 왜 그런 거예요?",
        "우리 둘 사주에 삼합이 되나요?",
        "자식이 부모를 극하고 충하면 힘들게 하는 건가요?",
        "이 사람이 저한테 귀인인가요?",
        "남자친구랑 저 사이에 무슨 합이 있어요?",
        "둘이 원진이 있다는데 괜찮을까요?",
    ],
)
def test_pair_structure_question_positive(question: str) -> None:
    assert pc.is_pair_structure_question(question)
    assert is_pair_question(question)


@pytest.mark.parametrize(
    "question",
    [
        "제 사주에 합이 많은데 좋은 건가요?",        # 한 사람의 명식 안
        "제 사주에 충이 많으면 어떤가요?",
        "남편 사주에 충이 많은데 괜찮을까요?",
        "남편이 올해 합격할 수 있을까요?",            # 작용 낱말이 아니다
        "올해 귀인이 있을까요?",                      # 사람을 가리키는 말이 없다
        "남편이랑 올해 충이 드나요?",                 # 운의 시점 — 두 명식의 구조가 아니다
        "우리 둘은 내년에 합이 들어오나요?",
        "남편이랑 사이가 너무 힘들어요",
        "형이 결혼을 언제 할까요",
    ],
)
def test_pair_structure_question_negative(question: str) -> None:
    assert not pc.is_pair_structure_question(question)
    assert not is_pair_question(question)


def test_partner_attached_relaxes_the_pair_frame() -> None:
    """상대 명식이 첨부된 턴은 두 사람을 놓는 말이 없어도 성립한다.

    한 사람의 명식 안을 묻는 질문과 운의 시점을 묻는 질문은 첨부가 있어도 제외한다.
    """
    for q in ("삼합이 되나요?", "원진살이 있으면 안 좋은 건가요?", "저한테 귀인인가요?"):
        assert not pc.is_pair_structure_question(q)
        assert pc.is_pair_structure_question(q, partner_attached=True)
    for q in ("제 사주에 합이 많은데 좋은 건가요?", "올해 충이 드나요?", "올해 귀인이 있을까요?"):
        assert not pc.is_pair_structure_question(q, partner_attached=True)


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("남편이 저 만나서 너무 편안하다는데 왜 그런 거예요?", True),
        ("저는 이 사람 만나면 왜 이렇게 마음이 급해질까요?", True),
        ("남편이 요즘 왜 이렇게 바쁠까요?", False),
        ("새 직장 사람들을 만나면 왜 긴장될까요?", False),
    ],
)
def test_pair_feel_why_question(question: str, expected: bool) -> None:
    assert pc.is_pair_feel_why_question(question) is expected


# ── ⑥ 파서 분류 ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "question",
    [
        "남편이랑 합충이 하나도 없는데 어떻게 만났을까요?",
        # 감정어가 있어도 공감 템플릿으로 빠지지 않는다.
        "엄마와 저는 극이라서 힘들어요. 왜 그런 거예요?",
        "우리 둘 사주에 삼합이 되나요?",
        "자식이 부모를 극하고 충하면 힘들게 하는 건가요?",
        "남편이 저 만나서 너무 편안하다는데 왜 그런 거예요?",
        "이 사람이 저한테 귀인인가요?",
    ],
)
def test_parser_routes_pair_structure_to_comparison(question: str) -> None:
    intent = parse_message(question, _TODAY).intents[0]
    assert intent.query_type is QueryType.COMPARISON
    assert intent.domain is Domain.RELATIONSHIP


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("제 사주에 합이 많은데 좋은 건가요?", QueryType.CHART_ANALYSIS),
        ("남편이 올해 합격할 수 있을까요?", QueryType.DOMAIN_ANALYSIS),
        ("남편이랑 사이가 너무 힘들어요", QueryType.EMOTIONAL_SUPPORT),
        ("올해 귀인이 있을까요?", QueryType.FORTUNE_OVERVIEW),
        ("남편이랑 올해 충이 드나요?", QueryType.FORTUNE_OVERVIEW),
    ],
)
def test_parser_keeps_other_questions(question: str, expected: QueryType) -> None:
    assert parse_message(question, _TODAY).intents[0].query_type is expected


# ── ⑦ 물은 작용 판정 줄 ─────────────────────────────────────────────────────


def test_asked_lines_answer_presence_from_table() -> None:
    table = _table(_HAP, "남편")
    lines = pc.asked_cross_lines(table, "남편이랑 합충이 있나요?")
    assert lines[0].startswith(
        "[물은 작용 — 엔진 판정] 사용자가 두 사람 사이의 작용(합·충)을 물었다."
    )
    hap = next(ln for ln in lines if ln.startswith("- 합: "))
    assert (
        "같은 자리 — 본인 월간 癸 ↔ 남편 월간 戊 천간합 / 본인 일간 丁 ↔ 남편 일간 壬 천간합"
    ) in hap
    assert "- 삼합: 亥卯未(木) 둘이 모여 갖춰짐" in lines     # 홑글자 '합'은 삼합까지 묻는 말이다
    clash = next(ln for ln in lines if ln.startswith("- 충: "))
    assert "같은 자리 — 본인 시간 癸 ↔ 남편 시간 丁 천간충" in clash


def test_asked_lines_say_absent_when_absent() -> None:
    table = _table(_MID)
    lines = pc.asked_cross_lines(table, "우리 둘 사주에 삼합이 되나요? 천간합은요? 귀인은요?")
    assert "- 삼합: 두 사람의 지지를 모아도 갖춰지는 삼합이 없다" in lines
    assert "- 귀인(천을귀인 교차): 어느 방향으로도 없다" in lines
    assert next(ln for ln in lines if ln.startswith("- 천간합: ")).startswith(
        "- 천간합: 같은 자리 없음"
    )
    assert len(lines) == len(set(lines))
    assert pc.asked_cross_lines(table, "궁합 봐 주세요") == []
    assert pc.asked_cross_lines(None, "삼합이 되나요?") == []


def test_asked_ctrl_line_names_controller() -> None:
    line = next(
        ln for ln in pc.asked_cross_lines(_table(_CTRL, "어머니"), "엄마와 저는 극이라서 힘들어요")
        if ln.startswith("- 극: ")
    )
    assert "본인 연간 己 ↔ 어머니 연간 壬 천간극(극하는 쪽: 본인)" in line
    assert "본인 일간 壬 ↔ 어머니 일간 戊 천간극(극하는 쪽: 어머니)" in line


# ── ⑧ 두 사람 사이 한마디 — 새 조건 ─────────────────────────────────────────

_DAY = {  # 일주만 보는 조건용 가상 날짜(시각은 같은 값)
    "丙子": "1980-01-04", "丁丑": "1980-01-05", "戊寅": "1980-01-06", "乙亥": "1980-01-03",
    "癸酉": "1980-01-01", "癸酉2": "1980-03-01",
}


def _day_pair(a: str, b: str) -> tuple[str, str]:
    return (f"{_DAY[a]} 10:30 female", f"{_DAY[b]} 10:30 male")


_COND_FIXTURES: dict[str, tuple[str, str]] = {
    "daystem:합": _HAP, "daystem:충": _CLASH, "daystem:극": _CTRL, "daybreak": _BREAK,
    "daypair:子丑": _day_pair("丙子", "丁丑"), "daypair:午未": _SIX,
    "daypair:寅亥": _day_pair("戊寅", "乙亥"), "daypair:巳申": _OVERLAP,
    "trine": _HAP, "samhyeong": _HAP, "sameday": _day_pair("癸酉", "癸酉2"),
}


def test_new_pair_conditions_hold_on_real_charts() -> None:
    """사전에 쓴 새 조건은 모두 실제 명식 쌍에서 성립한다(성립하지 않는 조건의 줄을 두지 않는다)."""
    data = json.loads((_INTERP / "pair_bank.json").read_text("utf-8"))
    used = {
        it["when"] for it in data["items"] if it["when"].partition(":")[0] in pb.CROSS_KINDS
    }
    assert used == set(_COND_FIXTURES)
    for when, (a, b) in _COND_FIXTURES.items():
        assert pb.PAIR_WHEN_RE.match(when), when
        facts = pb.pair_facts(_result(a), _result(b))
        assert facts is not None and pb.pair_when_holds(when, facts), when
        assert pb.pair_when_holds(when, pb.pair_facts(_result(b), _result(a))), when  # 순서 무관


def test_new_pair_conditions_do_not_hold_elsewhere() -> None:
    facts = pb.pair_facts(_result(_MID[0]), _result(_MID[1]))   # 辛酉 | 戊申 — 일간 土生金
    assert facts is not None
    for when in ("daystem:합", "daystem:충", "daystem:극", "daybreak", "trine", "samhyeong",
                 "sameday", "daypair:子丑"):
        assert not pb.pair_when_holds(when, facts), when
    # 육합 쌍 巳申의 파는 daybreak 가 아니다(겹침).
    overlap = pb.pair_facts(_result(_OVERLAP[0]), _result(_OVERLAP[1]))
    assert overlap is not None and not overlap.day_break
    # 한쪽이 혼자 갖춘 삼합은 trine 이 아니다(둘이 모여야 갖춰지는 경우만).
    one = pb.pair_facts(_result(_ONE_SIDE[0]), _result(_ONE_SIDE[1]))
    assert one is not None and not pb.pair_when_holds("trine", one)


def test_new_pair_condition_labels() -> None:
    def label(when: str) -> str:
        a, b = _COND_FIXTURES[when]
        facts = pb.pair_facts(_result(a), _result(b))
        assert facts is not None
        return pb.pair_when_label(when, facts)

    assert label("daystem:합") == "두 일간이 천간합(丁·壬)"
    assert label("daystem:충") == "두 일간이 천간충(甲·庚)"
    assert label("daystem:극") == "두 일간이 극(戊이 壬을 극)"
    assert label("daybreak") == "일지끼리 파(丑·辰)"
    assert label("daypair:巳申") == "두 일지 巳·申"
    assert label("trine") == "두 사람의 지지를 모으면 삼합(亥卯未)이 갖춰짐"
    assert label("samhyeong") == "두 사람의 지지를 모으면 삼형(丑戌未)이 갖춰짐"
    assert label("sameday") == "두 사람의 일주가 같음(癸酉)"


def test_pair_bank_grammar_and_lint_for_new_conditions() -> None:
    data = json.loads((_INTERP / "pair_bank.json").read_text("utf-8"))
    file = PairBankFile.model_validate(data)
    assert _lint_pair_bank(file) == []
    assert not pb.PAIR_WHEN_RE.match("daystem:형")
    assert not pb.PAIR_WHEN_RE.match("daypair:子")
    bad = file.model_copy(update={"items": [
        file.items[0].model_copy(update={"when": "daypair:丑子"}),   # 정렬 표기 위반
    ]})
    assert any("정해진 순서" in e for e in _lint_pair_bank(bad))
    # 놀림은 '~사이.' 꼴, '~하는 쪽.' 꼴과 글말 낱말은 쓰지 않는다.
    new = [it for it in data["items"] if it["when"].partition(":")[0] in pb.CROSS_KINDS]
    assert len(new) >= 20
    for it in new:
        assert not it["text"].endswith("쪽."), it["text"]
        assert not any(w in it["text"] for w in ("둘레", "까닭", "곁")), it["text"]
        if it["kind"] == "tease":
            assert it["text"].endswith("사이."), it["text"]


def test_scene_bank_self_chart_lines() -> None:
    """본인 명식 줄 — 합이 여럿인 명식·충이 있는 명식."""
    data = json.loads((_INTERP / "scene_bank.json").read_text("utf-8"))
    by_text = {it["text"]: it for it in data["items"]}
    wait = by_text[
        "혼자 다 정하려고 애쓰지 않는다. 다른 사람이 정하거나 분위기가 한쪽으로 기울 때까지 "
        "미뤄 두었다가 따라가는 편이 나중에 편하다."
    ]
    assert (wait["when"], wait["kind"]) == ("hapmany", "advice")
    ask = next(it for it in data["items"] if it["text"].startswith("가까운 사람 몇에게"))
    assert (ask["when"], ask["kind"]) == ("anyclash", "advice")
    changed = next(
        it for it in data["items"] if it["text"].startswith('"너를 만나고 내가 달라졌어"')
    )
    assert (changed["when"], changed["topics"]) == ("hapmany", ["love"])


# ── ⑨ 사전 검사 ─────────────────────────────────────────────────────────────


def test_pair_cross_text_schema_lint_and_no_source_names() -> None:
    raw = (_INTERP / "pair_cross_text.json").read_text("utf-8")
    file = PairCrossTextFile.model_validate(json.loads(raw))
    assert _lint_pair_cross_text(file) == []
    assert len(file.items) == 23 and all(not it.reviewed for it in file.items)
    # 작용 종류 9종은 종류 값과 같은 id 로 문구가 있다.
    assert {k.value for k in CrossKind} <= {it.id for it in file.items}
    for word in ("포스텔러", "초이", "유튜브", "라이브", "PD"):
        assert word not in raw, word
    for it in file.items:   # '몇 점'으로 매기는 말은 풀이 문구에 싣지 않는다
        assert "0점" not in it.text, it.id


def test_pair_cross_text_lint_rejects_bad_items() -> None:
    file = PairCrossTextFile.model_validate(
        json.loads((_INTERP / "pair_cross_text.json").read_text("utf-8"))
    )

    def with_text(item_id: str, text: str) -> PairCrossTextFile:
        return file.model_copy(update={"items": [
            it.model_copy(update={"text": text}) if it.id == item_id else it for it in file.items
        ]})

    banned = _lint_pair_cross_text(
        with_text("stem_hap", "이 작용이 있으면 반드시 천생연분으로 이어지는 사이다.")
    )
    assert any("금지 어휘 '반드시'" in e for e in banned)
    assert any("금지 어휘 '천생연분'" in e for e in banned)
    stray = _lint_pair_cross_text(
        with_text("stem_hap", "{who} 쪽이 자꾸 눈이 가서 한마디 얹게 되는 사이다.")
    )
    assert any("stem_hap 자리표시자" in e for e in stray)
    missing = _lint_pair_cross_text(
        with_text("samhyeong", "두 사람의 글자를 모으면 삼형이 갖춰져 서로 놓지 못한다.")
    )
    assert any("samhyeong 자리표시자" in e for e in missing)
    short = file.model_copy(update={"items": file.items[:-1] + [file.items[0]]})
    assert any("id 집합이 23종과 다름" in e for e in _lint_pair_cross_text(short))


# ── ⑩ 배선·플래그 ───────────────────────────────────────────────────────────


def test_cross_table_does_not_change_compat_signals() -> None:
    """교차 작용표는 궁합 신호·보완/마찰 수·끌림 등급을 건드리지 않는다."""
    a, b = _result(_HAP[0]), _result(_HAP[1])
    su, pu = build_birth_summary(a).useful_gods, build_birth_summary(b).useful_gods
    before = analyze_compatibility(a, b, su, pu)
    pc.pair_cross_block(a, b, question="남편이랑 합충이 있나요?")
    after = analyze_compatibility(a, b, su, pu)
    assert before is not None and after is not None
    assert compatibility_lines(before) == compatibility_lines(after)
    assert (before.harmony_count, before.friction_count) == (
        after.harmony_count, after.friction_count,
    )


def test_chat_compat_block_carries_cross_table(monkeypatch: pytest.MonkeyPatch) -> None:
    a = _result(_HAP[0])
    block = chat_service._compat_prompt_block(
        a, _birth(_HAP[1]), _TODAY, "남편", question="남편이랑 합충이 있나요?",
    )
    assert block is not None
    cross_at = block.index(pc.PAIR_CROSS_HEADER)
    assert block.index("[궁합 신호") < cross_at < block.index(pb.PAIR_HEADER)
    assert "- 일주 천간: 본인 丁 · 남편 壬 — 천간합" in block
    assert "[물은 작용 — 엔진 판정]" in block
    plain = chat_service._compat_prompt_block(a, _birth(_HAP[1]), _TODAY, "남편")
    assert plain is not None and pc.PAIR_CROSS_HEADER in plain
    assert "[물은 작용" not in plain          # 작용을 묻지 않은 궁합 질문
    monkeypatch.setattr(period_v2_config, "PAIR_CROSS_ENABLED", False)
    off = chat_service._compat_prompt_block(
        a, _birth(_HAP[1]), _TODAY, "남편", question="남편이랑 합충이 있나요?",
    )
    assert off is not None and pc.PAIR_CROSS_HEADER not in off and "[물은 작용" not in off
    assert "두 일간이 천간합" not in off       # 새 조건의 한마디 줄도 빠진다


def test_report_compat_block_carries_cross_table(monkeypatch: pytest.MonkeyPatch) -> None:
    a, b = _result(_HAP[0]), _result(_HAP[1])
    su, pu = build_birth_summary(a).useful_gods, build_birth_summary(b).useful_gods
    data = SimpleNamespace(
        compatibility=analyze_compatibility(a, b, su, pu), result=a, partner_result=b,
        today=_TODAY, hour_unknown=False, partner_label="남편",
    )
    lines = report_service._ReportData.compatibility_block(data)
    assert pc.PAIR_CROSS_HEADER in lines
    assert "- 일주 천간: 본인 丁 · 남편 壬 — 천간합" in lines
    assert not any(ln.startswith("[물은 작용") for ln in lines)   # 리포트에는 질문이 없다
    monkeypatch.setattr(period_v2_config, "PAIR_CROSS_ENABLED", False)
    assert pc.PAIR_CROSS_HEADER not in report_service._ReportData.compatibility_block(data)
    data.compatibility = None
    assert pc.PAIR_CROSS_HEADER not in report_service._ReportData.compatibility_block(data)


def test_flag_off_removes_block_and_new_condition_lines(monkeypatch: pytest.MonkeyPatch) -> None:
    a, b = _result(_HAP[0]), _result(_HAP[1])
    on = {it["when"] for it in pb.matched_pair_items(a, b)}
    assert {"daystem:합", "trine", "samhyeong"} <= on
    assert pc.pair_cross_block(a, b)
    assert period_v2_config.active_versions()["pair_cross_enabled"] is True   # 기본 ON
    monkeypatch.setattr(period_v2_config, "PAIR_CROSS_ENABLED", False)
    off = {it["when"] for it in pb.matched_pair_items(a, b)}
    assert off == {w for w in on if w.partition(":")[0] not in pb.CROSS_KINDS}
    assert pc.pair_cross_block(a, b) == []
    assert period_v2_config.active_versions()["pair_cross_enabled"] is False


def test_absent_directive_forbids_guessing() -> None:
    """맞댈 명식이 없는 턴의 지시문 — 작용을 스스로 계산하지 않게 한다."""
    text = pc.PAIR_CROSS_ABSENT_DIRECTIVE
    assert text.startswith("[두 사람 작용 — 엔진 계산값 없음]")
    assert "스스로 계산하거나 짐작해 말하지 않는다" in text
