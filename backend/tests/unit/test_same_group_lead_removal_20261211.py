"""같은 군 강조 문장의 머리 구절 삭제 — '천간과 지지가 같은 성격의 글자라'.

docs/17 §48, dict.v1.28.

2026-12-11 데굴님: 오늘 카드 조언 줄("오늘은 천간과 지지가 같은 성격의 글자라 사람 때문에 지치고
애쓴 만큼 결과가 안 나오기 쉬운 날이에요. …")을 예로 "'오늘은 천간과 지지가 같은 성격의 글자라'라는
부분은 그만큼 운이 강하게 들어온다라는 의미라 사실 서술 부분에서는 필요없는 내용 아니야?" → 제안 뒤
"그래".

머리 구절은 왜 강한지의 근거이지 무슨 일이 생기는지가 아니다. 연·월 문장은 뒤의 '유독 심해져요'·
'심해져요'가 강도를 이미 말하고, 일 문장은 강도 낱말이 없어 구절이 용어(천간·지지)만 남겼다.

지키는 것: ① 버전 경계(12/11 보드는 종전 계약) ② 고친 범위 = 같은 군 강조 15문장 + 이음 문장 1개
③ 새 문장 = 종전 문장에서 머리 구절만 뺀 것(일 문장은 그 자리에 '유독') ④ 강도 낱말이 문장마다
남는다 ⑤ 같은 군 날의 실제 보드 조언 줄 ⑥ 채팅용 지시어 변환 ⑦ 문체 전용(카드 판정 불변)
⑧ 강조 문장 뒤에 오는 문장과 '유독'이 겹치지 않는다(비겁 일 장면 한 문장에서 '유독' 삭제).
"""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Iterator

import pytest

from saju_api.services import daily_fortune_polish as polish
from saju_engines import daily_ilju_fortune as M
from saju_engines import simple_reading as S
from saju_engines.daily_fortune_v2 import compute_board_v2
from saju_shared_types.daily_fortune import (
    DICT_VERSION,
    DICT_VERSION_BEFORE_SAME_GROUP_LEAD_REMOVAL,
    SAME_GROUP_LEAD_REMOVAL_EFFECTIVE_FROM,
    active_dict_version,
)

_FROM = SAME_GROUP_LEAD_REMOVAL_EFFECTIVE_FROM  # 2026-12-12
_BEFORE = _FROM - dt.timedelta(days=1)
_LEAD = "천간과 지지가 같은 성격의 글자라 "
_HANJA = re.compile(r"[一-鿿]")
_TABLES = ("year_same_group", "month_same_group", "day_same_group")
#: 일진 천간과 지지 본기가 같은 오행인 날 — 어느 일간에게나 같은 군이라 60장 모두 강조가 붙는다.
_SAME_ELEMENT_DAYS = (
    "甲寅", "乙卯", "丙午", "丁巳", "戊辰", "戊戌", "己丑", "己未", "庚申", "辛酉", "壬子", "癸亥",
)
#: 지평 → (문장 머리, 머리 구절 자리에 들어간 말)
_HEAD = {"year": ("올해는 ", ""), "month": ("이번 달은 ", ""), "day": ("오늘은 ", "유독 ")}


def _templates(d: dt.date) -> dict:
    return M.load_daily_dicts_for(d).templates


def _simple(d: dt.date) -> dict:
    return _templates(d)["simple_layer"]


def _walk(value: object, path: str = "") -> Iterator[tuple[str, str]]:
    """사전의 문장 전부 — (경로, 문장). 주석 키(note·decision_ref·since)와 버전은 건너뛴다."""
    if isinstance(value, dict):
        for key, child in value.items():
            if key in ("note", "decision_ref", "since", "version"):
                continue
            yield from _walk(child, f"{path}/{key}")
    elif isinstance(value, list):
        for i, child in enumerate(value):
            yield from _walk(child, f"{path}[{i}]")
    elif isinstance(value, str):
        yield path, value


# ── ① 버전 경계 ─────────────────────────────────────────────────────────────


def test_version_boundary_starts_on_dec_12_board() -> None:
    assert DICT_VERSION == "dict.v1.29"
    assert DICT_VERSION_BEFORE_SAME_GROUP_LEAD_REMOVAL == "dict.v1.27"
    assert _FROM == dt.date(2026, 12, 12)
    assert active_dict_version(_FROM) == "dict.v1.28"
    assert active_dict_version(_BEFORE) == "dict.v1.27"  # 12/11 보드는 이미 생성됐다
    # 반례: 이전 계약은 종전 문장 그대로다.
    old = _simple(_BEFORE)
    for table in _TABLES:
        for group in S.GROUPS:
            assert _LEAD in old[table][group], (table, group)


# ── ② 고친 범위 ─────────────────────────────────────────────────────────────


def test_changed_scope_is_the_fifteen_emphasis_sentences_and_one_follow_up() -> None:
    """사전 전체에서 달라진 문장은 같은 군 강조 15개와 그 뒤에 오는 이음 문장 1개뿐이다."""
    new, old = dict(_walk(_templates(_FROM))), dict(_walk(_templates(_BEFORE)))
    assert set(new) == set(old)
    changed = {p for p in old if new[p] != old[p]}
    follow_up = "/month_layer/day_scene/비겁+비겁[1]"
    assert changed == {
        f"/simple_layer/{table}/{group}" for table in _TABLES for group in S.GROUPS
    } | {follow_up}
    # 이음 문장은 '유독' 한 낱말만 빠졌다(새 머리 '오늘은 유독' 바로 뒤에 와서 겹친다).
    assert old[follow_up] == "앞사람이 유독 신경 쓰일 수 있어요. 내 순서만 챙기세요."
    assert new[follow_up] == old[follow_up].replace("유독 ", "")
    # 반례: '강하게 영향받을 수 있어요'와 짝을 이루는 간여지동 달 문장은 그대로 둔다.
    lead = _simple(_FROM)["strong_month_lead"]
    assert lead == _simple(_BEFORE)["strong_month_lead"]
    assert lead.startswith("{months}에는 천간과 지지가 모두 같은 성격의 글자")


# ── ③④ 새 문장 = 머리 구절만 뺀 것 · 강도 낱말은 남는다 ─────────────────────


@pytest.mark.parametrize("horizon", S.HORIZONS)
@pytest.mark.parametrize("group", S.GROUPS)
def test_new_sentence_is_old_sentence_without_the_lead(horizon: str, group: str) -> None:
    head, filler = _HEAD[horizon]
    new = _simple(_FROM)[f"{horizon}_same_group"][group]
    old = _simple(_BEFORE)[f"{horizon}_same_group"][group]
    assert old.startswith(head + _LEAD)
    assert new == head + filler + old[len(head + _LEAD):]
    # 용어 비노출(§3) — 천간·지지를 화면 문장에 쓰지 않는다.
    assert "천간" not in new and "지지" not in new and "글자" not in new


@pytest.mark.parametrize("group", S.GROUPS)
def test_strength_word_remains_on_every_horizon(group: str) -> None:
    """머리 구절이 말하던 '강하다'는 뜻이 낱말로 남는다 — 구절만 빼면 보통 날과 무게가 같아진다."""
    simple = _simple(_FROM)
    assert simple["year_same_group"][group].endswith("유독 심해져요.")
    assert simple["month_same_group"][group].endswith("심해져요.")
    day = simple["day_same_group"][group]
    assert day.startswith("오늘은 유독 ") and day.count("유독") == 1
    assert day.endswith("쉬운 날이에요.")


def test_changed_sentences_pass_text_policy() -> None:
    simple = _simple(_FROM)
    sentences = [simple[t][g] for t in _TABLES for g in S.GROUPS]
    assert len(set(sentences)) == 15
    for sentence in sentences:
        assert not _HANJA.search(sentence), sentence
        assert not any(word in sentence for word in polish._FORBIDDEN), sentence
        assert not any(g in sentence for g in S.GROUPS), sentence  # 용어 비노출(§3)


# ── ⑤ 실제 보드 조언 줄 ─────────────────────────────────────────────────────


def _same_group_day() -> dt.date:
    """경계일부터 60일 안에서 일진 천간·지지가 己 일간에게 같은 군(인성)인 첫 날."""
    return next(
        d for d in (_FROM + dt.timedelta(days=i) for i in range(61))
        if (c := M.build_day_context(d)).day_stem + c.day_branch in ("丙午", "丁巳")
    )


def test_board_advice_on_a_same_group_day_has_no_lead() -> None:
    day = _same_group_day()
    ctx = M.build_day_context(day)
    # 이 파일은 v1.28 계약(12/12~12/30)을 지킨다 — 그 날이 12/31 뒤여도 사전은 경계일의 것을 쓴다
    # (v1.29 가 인성 강조 문장을 바꿨다, docs/17 §54).
    board = compute_board_v2(ctx, M.load_daily_dicts_for(_FROM))
    cards = [f for f in board.fortunes if f.ilju.startswith("己")]
    assert len(cards) == 6
    for card in cards:
        assert card.advice is not None
        assert card.advice.startswith("오늘은 유독 의욕이 꺼져 할 일을 미루기 쉬운 날이에요. ")
        assert "천간과 지지" not in card.advice
    # 반례: 같은 날을 이전 사전으로 계산하면 머리 구절이 붙는다 — 달라진 것은 사전 문장뿐이다.
    old_board = compute_board_v2(ctx, M.load_daily_dicts_for(_BEFORE))
    old_cards = [f for f in old_board.fortunes if f.ilju.startswith("己")]
    for new_card, old_card in zip(cards, old_cards, strict=True):
        assert old_card.advice is not None
        assert old_card.advice.startswith("오늘은 " + _LEAD)
        assert new_card.advice == old_card.advice.replace("오늘은 " + _LEAD, "오늘은 유독 ")
        assert new_card.advice.count("유독") == 1
    # 일진 천간·지지가 같은 오행이면 어느 일간에게나 같은 군이다 — 그 날은 60장 모두 강조가 붙는다.
    assert all(f.advice and f.advice.startswith("오늘은 유독 ") for f in board.fortunes)


def test_no_strength_word_on_a_day_without_same_group() -> None:
    """반례: 일진 천간·지지 오행이 다른 날에는 어느 카드에도 강조 문장이 붙지 않는다."""
    day = next(
        d for d in (_FROM + dt.timedelta(days=i) for i in range(61))
        if (c := M.build_day_context(d)).day_stem + c.day_branch == "甲子"  # 木 천간 · 水 지지
    )
    dicts = M.load_daily_dicts_for(day)
    emphasis = set(dicts.templates["simple_layer"]["day_same_group"].values())
    board = compute_board_v2(M.build_day_context(day), dicts)
    assert len(board.fortunes) == 60
    for card in board.fortunes:
        assert card.advice is not None
        assert not card.advice.startswith("오늘은 유독 "), card.advice
        assert not any(card.advice.startswith(e) for e in emphasis)


# ── ⑧ 강조 문장 뒤에 오는 문장과 '유독'이 겹치지 않는다 ─────────────────────


@pytest.mark.parametrize("group", S.GROUPS)
def test_follow_up_sentences_do_not_repeat_the_strength_word(group: str) -> None:
    """강조 문장 바로 뒤에 올 수 있는 문장에 '유독'이 없다(같은 군 일 장면·천간합·내 일주 이음)."""
    month = _templates(_FROM)["month_layer"]
    follow_ups = [
        *month["day_scene"][f"{group}+{group}"],
        *month["stem_hap_same"].get(group, []),  # 천간합은 일간에게 재성·관성인 글자와만 맺는다
        *month["own_pillar_same"],
    ]
    assert follow_ups
    for sentence in follow_ups:
        assert "유독" not in sentence, sentence


def test_every_card_on_same_group_days_says_the_strength_word_once() -> None:
    """경계일부터 60일(60갑자 한 바퀴) — 강조가 붙는 날의 모든 카드 조언 줄에 '유독'은 한 번이다."""
    checked = 0
    for i in range(60):
        day = _FROM + dt.timedelta(days=i)
        ctx = M.build_day_context(day)
        if ctx.day_stem + ctx.day_branch not in _SAME_ELEMENT_DAYS:
            continue
        board = compute_board_v2(ctx, M.load_daily_dicts_for(day))
        for card in board.fortunes:
            assert card.advice is not None and card.advice.startswith("오늘은 유독 ")
            assert card.advice.count("유독") == 1, (day, card.ilju, card.advice)
            assert "천간과 지지" not in card.advice
            checked += 1
    assert checked == len(_SAME_ELEMENT_DAYS) * 60


# ── ⑥ 채팅 지시어 변환 ──────────────────────────────────────────────────────


def test_chat_scoped_reads_naturally_without_the_lead() -> None:
    simple = _simple(_FROM)
    assert S.chat_scoped(simple["day_same_group"]["비겁"], "day") == (
        "이 날은 유독 사람 때문에 지치고 애쓴 만큼 결과가 안 나오기 쉬운 날이에요."
    )
    assert S.chat_scoped(simple["month_same_group"]["관성"], "month") == (
        "이 달은 일이 몰리고 구설에 오르는 일이 심해져요."
    )


# ── ⑦ 문체 전용 ─────────────────────────────────────────────────────────────


def test_board_cards_unchanged_by_this_revision() -> None:
    """같은 날을 이전 사전으로 계산해도 카드의 사건·확률·로또·장소·헤드라인이 같다."""
    ctx = M.build_day_context(_FROM)
    new = compute_board_v2(ctx, M.load_daily_dicts_for(_FROM))
    old = compute_board_v2(ctx, M.load_daily_dicts_for(_BEFORE))
    for a, b in zip(new.fortunes, old.fortunes, strict=True):
        assert a.headline == b.headline
        assert [(e.event_key, e.probability) for e in a.events] == [
            (e.event_key, e.probability) for e in b.events
        ]
        assert a.lotto_phrase == b.lotto_phrase and a.lucky_place == b.lucky_place
