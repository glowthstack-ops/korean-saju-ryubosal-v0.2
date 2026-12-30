"""인성운의 사람 쪽 체감·겹치는 달·재성이 겉에 없는 원국·남성 명식의 군겁쟁재.

docs/17 §54, dict.v1.29.
2026-12-30 데굴님 "오늘의 운세까지 활용할 수 있는 단식 풀이야. 이 내용을 활용해서
단식풀이관련 로직을 업그레이드 해보자." → "그래 제안대로 진행해, 정인은 일·사람·몸으로 바꾸고
궁합은 표지로만".

지키는 것: ① 버전 경계(12/30 보드는 종전 계약) ② 겹치는 달 판정(2026년 戊·己 일간 5~10월 = 월운
지지·계절·월운 천간·쏠림 달의 합) ③ 패널·채팅 문단·세운×월운 연결이 같은 판정을 쓴다 ④ 부담 쪽
조건 줄은 엔진이 기신·구신으로 확인한 인성 해에만(패널에는 없음) ⑤ 화면 문장에 명리 용어 없음
⑥ 재성이 겉에 없는 원국 한 줄(시주 미상 제외) ⑦ 궁합 표지는 남성 명식에만, 수·끌림 불변.

반례가 있는 단언만 둔다. 명식은 모두 임의 날짜다(실제 인물 아님).
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

from saju_api.services.manse_service import calculate
from saju_engines import daily_ilju_fortune as M
from saju_engines import daily_month_layer as L
from saju_engines import simple_reading as S
from saju_engines.compatibility_engine import (
    CAUTION_FIRST_HEADER,
    analyze_compatibility,
    compatibility_lines,
)
from saju_engines.context_reducer import build_birth_summary
from saju_engines.wealth_lecture import wealth_unseen, wealth_vessel_lines
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.compatibility import CompatDirection, CompatSignalKind
from saju_shared_types.daily_fortune import (
    DICT_VERSION,
    DICT_VERSION_BEFORE_RESOURCE_RELATION,
    RESOURCE_RELATION_EFFECTIVE_FROM,
    DailyYearStemFlow,
    active_dict_version,
)
from saju_shared_types.enums import Branch, Stem
from saju_shared_types.manse_result import ManseV2Result

_DICTS = Path(__file__).resolve().parents[2] / "dictionaries"
_FROM = RESOURCE_RELATION_EFFECTIVE_FROM  # 2026-12-31 — 丙午년 庚子월(겹치는 달 5~10월은 지남)
_BEFORE = _FROM - dt.timedelta(days=1)
_JUNE = dt.date(2026, 6, 20)  # 丙午년 甲午월 — 겹치는 달 한가운데
_BYEONGO = (Stem("丙"), Branch("午"))  # 2026
_JEONGMI = (Stem("丁"), Branch("未"))  # 2027
_TERMS = (
    "비견", "겁재", "식신", "상관", "편재", "정재", "편관", "정관", "편인", "정인",
    "비겁", "식상", "재성", "관성", "인성", "세운", "월운", "천간", "용신", "기신",
)  # '지지'는 일상어('늘어지지 않게')에 걸려 넣지 않는다


def _layers(d: dt.date) -> tuple[dict, dict]:
    t = M.load_daily_dicts_for(d).templates
    return t["simple_layer"], t["month_layer"]


def _year_flow(ctx_date: dt.date, stem_ko: str) -> DailyYearStemFlow:
    """`ctx_date` 의 간지로 본 올해의 흐름 — 사전은 새 계약(v1.29)."""
    simple, layer = _layers(_FROM)
    flows = L.year_flow(M.build_day_context(ctx_date), simple, layer)
    return next(f for f in flows if f.day_stem_ko == stem_ko)


def _chart(d: str, t: str | None, g: str) -> ManseV2Result:
    return calculate(BirthInput(
        birth_date=d, birth_time=t, birth_time_unknown=t is None, birth_place_name="서울",
        gender=g, reference_date="2026-12-30",
    ))


# ── 버전 경계 ─────────────────────────────────────────────────


def test_version_boundary_starts_on_dec_31_board() -> None:
    assert DICT_VERSION == "dict.v1.29" and DICT_VERSION_BEFORE_RESOURCE_RELATION == "dict.v1.28"
    assert _FROM == dt.date(2026, 12, 31)
    assert active_dict_version(_FROM) == "dict.v1.29"
    assert active_dict_version(_BEFORE) == "dict.v1.28"  # 12/30 보드는 이미 생성됐다
    (new_s, new_m), (old_s, old_m) = _layers(_FROM), _layers(_BEFORE)
    assert "year_overlap_span" in new_s and "year_overlap_group" in new_m
    assert "drain" in new_s["year_cond"]
    assert new_s["god_axes"]["정인"] == ["일", "사람", "몸"]
    # 반례: 이전 계약에는 새 키가 없고 정인의 세 영역도 종전 그대로다.
    assert "year_overlap_span" not in old_s and "year_overlap_group" not in old_m
    assert "drain" not in old_s["year_cond"]
    assert old_s["god_axes"]["정인"] == ["일", "몸", "돈"]
    assert old_s["god_scene"]["편인"]["사람"] != new_s["god_scene"]["편인"]["사람"]


# ── 겹치는 달 판정 ─────────────────────────────────────────────


def test_overlap_months_of_2026_for_earth_stems_are_may_to_october() -> None:
    for dm in ("戊", "己"):
        months = [m for m, _b in S.overlap_months(Stem(dm), *_BYEONGO)]
        assert months == [5, 6, 7, 8, 9, 10]
    # 달마다 걸리는 까닭이 다르다 — 5·6월 월운 지지, 7월 계절, 8·9월 월운 천간, 10월 쏠림 달.
    dm, (ys, yb) = Stem("戊"), _BYEONGO
    by_no = {no: (ms, mb) for ms, mb, no in S.month_ganji_of_year(ys)}
    assert S.is_overlap_month(dm, ys, *by_no[7])  # 乙未 — 천간·지지 본기는 인성이 아니다
    assert S._GROUP_OF[S.ten_god_name(dm, by_no[7][0])] == "관성"
    assert not S.is_overlap_month(dm, ys, *by_no[10])  # 戊戌 — 겹침이 아니라 쏠림 달로 든다
    assert S.is_surge_month(dm, ys, yb, *by_no[10])
    # 반례: 4월(壬辰)·11월(己亥)은 어느 판정에도 걸리지 않는다.
    for no in (4, 11):
        assert not S.is_overlap_month(dm, ys, *by_no[no])
        assert not S.is_surge_month(dm, ys, yb, *by_no[no])
    # 다른 해는 달이 달라진다 — 2027 丁未년은 5~7월뿐이다.
    assert [m for m, _b in S.overlap_months(Stem("戊"), *_JEONGMI)] == [5, 6, 7]


def test_month_runs_label_groups_consecutive_months() -> None:
    assert S.month_runs_label([5, 6, 7, 8, 9, 10]) == "5~10월"
    assert S.month_runs_label([2, 3, 4, 10, 11]) == "2~4월, 10·11월"
    assert S.month_runs_label([2, 3, 11, 12, 1]) == "2·3월, 11월~다음 해 1월"
    assert S.month_runs_label([12, 1]) == "12월·다음 해 1월"
    assert S.month_runs_label([7]) == "7월"
    # 반례: 1월은 그 세운의 마지막 달이라 2월과 이어진 달로 묶지 않는다.
    assert S.month_runs_label([1, 2]) == "2월, 다음 해 1월"


def test_year_overlap_line_only_for_groups_in_dictionary() -> None:
    simple, _ = _layers(_FROM)
    line = S.year_overlap_line(Stem("戊"), *_BYEONGO, simple)
    assert line is not None and line.startswith("올해 가운데 5~10월은 ")
    assert "서운" in line and "말없이 멀어지" in line and line.endswith("가려 보세요.")
    # 지난 구간은 과거형이고 권유 문장이 빠진다.
    past = S.year_overlap_line(Stem("戊"), *_BYEONGO, simple, passed=True)
    assert past is not None and "때였어요" in past and "가려 보세요" not in past
    # 반례: 丙午년이 관성인 庚 일간은 겹치는 달이 있어도 문장이 없다(사전에 인성만 있다).
    assert S.overlap_months(Stem("庚"), *_BYEONGO)
    assert S.year_overlap_line(Stem("庚"), *_BYEONGO, simple) is None
    # 반례: 이전 계약 사전에는 키가 없어 줄이 없다.
    assert S.year_overlap_line(Stem("戊"), *_BYEONGO, _layers(_BEFORE)[0]) is None


# ── 패널·채팅·세운×월운 연결이 같은 판정을 쓴다 ───────────────────


def test_year_panel_carries_overlap_line_in_tense_of_today() -> None:
    now = _year_flow(_JUNE, "무")
    assert now.phase is not None
    live = [p for p in now.phase if "5~10월" in p]
    assert len(live) == 1 and "겹치는 때예요" in live[0]
    done = _year_flow(_FROM, "무")
    assert done.phase is not None
    gone = [p for p in done.phase if "5~10월" in p]
    assert len(gone) == 1 and "겹치는 때였어요" in gone[0]
    # 반례: 庚 일간 탭에는 그 줄이 없다.
    other = _year_flow(_JUNE, "경")
    assert not any("겹치는 때" in p for p in (other.phase or []))


def test_month_link_uses_group_sentence_on_overlap_months() -> None:
    _, layer = _layers(_FROM)
    dm, (ys, yb) = Stem("戊"), _BYEONGO
    by_no = {no: (ms, mb) for ms, mb, no in S.month_ganji_of_year(ys)}
    want = S.link_scoped(layer["year_overlap_group"]["인성"])
    for no in (5, 6, 7, 8, 9):
        assert S.year_month_link(dm, ys, *by_no[no], layer, year_branch=yb) == want
    assert "서운" in want
    # 반례: 10월은 쏠림 달 문장, 4월은 순서쌍 연결 문장이다.
    assert S.year_month_link(dm, ys, *by_no[10], layer, year_branch=yb) == S.link_scoped(
        layer["year_surge"]["인성"]
    )
    assert S.year_month_link(dm, ys, *by_no[4], layer, year_branch=yb) == S.link_scoped(
        layer["year_link"]["인성>재성"]
    )
    # 반례: 관성 해(庚 일간)의 겹침 달은 종전 공통 문장이고, 계절만 겹친 달은 겹침으로 보지 않는다.
    geng = Stem("庚")
    assert S.year_month_link(geng, ys, *by_no[5], layer, year_branch=yb) == S.link_scoped(
        layer["year_overlap"]
    )
    assert S.year_month_link(geng, ys, *by_no[7], layer, year_branch=yb) != S.link_scoped(
        layer["year_overlap"]
    )


def test_chat_year_paragraph_carries_overlap_line() -> None:
    simple, layer = _layers(_FROM)
    this_year = S.simple_reference_line(
        "戊", "丙午", "year", simple, layer, year=2026, today=_FROM,
    )
    assert "이 해 가운데 5~10월은" in this_year and "겹치는 때였어요" in this_year
    next_year = S.simple_reference_line(
        "戊", "丁未", "year", simple, layer, year=2027, today=_FROM,
    )
    assert "이 해 가운데 5~7월은" in next_year and "겹치는 때예요" in next_year
    # 반례: 관성 해인 庚 일간 문단에는 없다.
    assert "겹치는 때" not in S.simple_reference_line(
        "庚", "丙午", "year", simple, layer, year=2026, today=_FROM,
    )


# ── 부담 쪽 조건 줄 ─────────────────────────────────────────────


def test_drain_line_needs_adverse_role_confirmed_by_engine() -> None:
    simple, _ = _layers(_FROM)
    hit = S.year_condition_hits(Stem("戊"), *_BYEONGO, simple, roles={"火": "기신"})
    assert len(hit) == 1 and "우울감·칩거·무기력" in hit[0] and "화(불)" in hit[0]
    assert S.year_condition_hits(Stem("戊"), *_BYEONGO, simple, roles={"火": "구신"}) == hit
    # 반례: 용신·한신이거나 역할을 모르면 싣지 않는다.
    for roles in ({"火": "용신"}, {"火": "한신"}, {}, None):
        assert S.year_condition_hits(Stem("戊"), *_BYEONGO, simple, roles=roles) == []
    # 반례: 인성 해가 아니면(庚 일간 — 관성 해) 기신이어도 이 줄이 없다.
    assert S.year_condition_hits(Stem("庚"), *_BYEONGO, simple, roles={"火": "기신"}) == []
    # 반례: 판정이 없는 패널 조건 줄에는 들어가지 않는다.
    panel = S.year_condition_lines(Stem("戊"), *_BYEONGO, simple)
    assert not any("우울감" in line for line in panel)


# ── 문장 정책 ───────────────────────────────────────────────────


def test_screen_sentences_have_no_terms_and_keep_source_scenes() -> None:
    simple, layer = _layers(_FROM)
    scene = simple["god_scene"]
    screen = [
        scene["편인"]["사람"], scene["편인"]["연애"], scene["정인"]["사람"], scene["정인"]["연애"],
        simple["year_same_group"]["인성"], simple["month_same_group"]["인성"],
        simple["day_same_group"]["인성"], simple["strong_month"]["인성"],
        simple["year_tone"]["인성+인성"], simple["year_overlap_span"]["인성"],
        layer["year_overlap_group"]["인성"], *layer["day_scene"]["인성+인성"],
    ]
    for text in screen:
        assert not [t for t in _TERMS if t in text], text
    # 원문 장면 — 넘어갔던 일이 떠오름 / 서운함 / 굳이 / 챙겨 주는 사람 / 새 사람 / 부당한 대우.
    assert "전에는 넘어갔던 일" in scene["편인"]["사람"] and "새 사람" in scene["편인"]["사람"]
    assert "굳이" in scene["편인"]["연애"]
    assert "서운" in scene["정인"]["사람"] and "챙겨 주는 사람" in scene["정인"]["사람"]
    assert "부당하다 싶은 대우" in simple["year_overlap_span"]["인성"]
    # 반례: 정지·아픔은 쏠림 달 문장에만 둔다(§46) — 새 문장들에 옮기지 않았다.
    for text in screen:
        assert "멈추" not in text and "아프" not in text
    # 같은 군 날의 강조 문장은 강도 낱말을 지킨다(§48).
    assert "유독" in simple["day_same_group"]["인성"]


def test_brief_chips_follow_axes_of_jeongin() -> None:
    chips = json.loads(
        (_DICTS / "interpretations" / "flow_brief_text.json").read_text(encoding="utf-8")
    )["chips"]
    simple, _ = _layers(_FROM)
    assert list(chips["정인"]) == simple["god_axes"]["정인"] == ["일", "사람", "몸"]
    assert "서운" in chips["정인"]["사람"]["watch"]
    # 반례: 편인의 세 영역은 그대로다.
    assert list(chips["편인"]) == simple["god_axes"]["편인"] == ["일", "사람", "몸"]


# ── 재성이 겉에 없는 원국 ───────────────────────────────────────


def test_wealth_unseen_line_only_when_no_visible_wealth() -> None:
    unseen = _chart("1966-06-19", "02:30", "male")  # 丙午 甲午 己酉 乙丑
    assert wealth_unseen(unseen)
    lines = [ln for ln in wealth_vessel_lines(unseen) if ln.startswith("재성이 겉에 없는 원국: ")]
    assert len(lines) == 1
    assert "조용히 모아 두는" in lines[0] and "재물이 없다는 뜻이 아니" in lines[0]
    # 반례: 재성이 지지 본기에 있는 명식(시지 戌의 본기 戊 — 乙 일간의 정재).
    seen = _chart("1980-03-13", "21:30", "male")  # 庚申 己卯 乙酉 丙戌
    assert not wealth_unseen(seen)
    assert not any("재성이 겉에 없는 원국" in ln for ln in wealth_vessel_lines(seen))
    # 반례: 시주를 모르면 '없음'을 확정하지 않는다.
    no_hour = _chart("1966-06-19", None, "male")
    assert not wealth_unseen(no_hour)


# ── 궁합: 남성 명식의 군겁쟁재 ───────────────────────────────────


def _report(a: ManseV2Result, b: ManseV2Result):
    rep = analyze_compatibility(
        a, b, build_birth_summary(a).useful_gods, build_birth_summary(b).useful_gods,
        self_label="본인", partner_label="상대",
    )
    assert rep is not None
    return rep


def test_contested_wealth_signal_marks_male_chart_only() -> None:
    plain_f = _chart("1980-03-13", "21:30", "female")
    plain_m = _chart("1980-03-13", "21:30", "male")
    gj_m = _chart("1996-11-07", "12:30", "male")  # 丙子 戊戌 戊申 戊午 — 군겁쟁재 성립
    gj_f = _chart("1996-11-07", "12:30", "female")
    assert any(p.pattern_id == "GUNGEOP_JAENGJAE" for p in (gj_m.structure_patterns or []))
    assert any(p.pattern_id == "GUNGEOP_JAENGJAE" for p in (gj_f.structure_patterns or []))

    rep = _report(plain_f, gj_m)
    marks = [s for s in rep.signals if s.kind is CompatSignalKind.CONTESTED_WEALTH_MALE]
    assert len(marks) == 1 and marks[0].detail.startswith("상대 명식에 군겁쟁재 성립")
    assert marks[0].auxiliary and marks[0].direction is CompatDirection.NEUTRAL
    lines = compatibility_lines(rep)
    head = lines.index(CAUTION_FIRST_HEADER)
    assert "군겁쟁재(남성 명식·주의)" in lines[head + 1]
    # 가볍게만 언급하라는 보조 블록에는 들어가지 않는다.
    aux_from = next((i for i, ln in enumerate(lines) if ln.startswith("[참고 — 보조 신살")), None)
    if aux_from is not None:
        assert not any("군겁쟁재(남성 명식·주의)" in ln for ln in lines[aux_from:])

    # 반례: 같은 명식이 여성이면 표지가 없고, 보완·마찰 수와 끌림은 표지 유무와 무관하게 같다.
    rep_f = _report(plain_m, gj_f)
    assert not [s for s in rep_f.signals if s.kind is CompatSignalKind.CONTESTED_WEALTH_MALE]
    assert CAUTION_FIRST_HEADER not in compatibility_lines(rep_f)
    same = _report(plain_f, gj_f)  # 상대만 성별이 다른 같은 명식
    assert (rep.harmony_count, rep.friction_count) == (same.harmony_count, same.friction_count)
    # 반례: 군겁쟁재가 없는 남성 명식에는 표지가 없다.
    rep_plain = _report(plain_f, plain_m)
    assert not [s for s in rep_plain.signals if s.kind is CompatSignalKind.CONTESTED_WEALTH_MALE]
