"""원국 천간의 뿌리 표기 · 충·형 기본 결 · 떨어진 천합지합 표기(2026-12-31).

SSOT: doc/v2_2/EXTERNAL_TEXT_GAP_STUDY_NOTES_79_83_20261231.md §5·§6. 전부 서술 전용이다(점수·용신·
격국·사건 후보 불변). 실사례 명식(1980-11-22 09:40 서울 남, 庚申·丁亥·己亥·己巳, 공망 辰巳)과 기둥
값만 가진 대역 명식으로 판정을 고정한다.
"""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import pytest

from saju_api.services.manse_service import calculate
from saju_engines import period_v2_config
from saju_engines.chart_interpretation import build_chart_interpretation
from saju_engines.context_reducer import build_birth_summary, serialize_chart_prefix
from saju_engines.daewoon_natal_relations import DAEWOON_NATAL_RELATION_RULE
from saju_engines.hap_lines import cheonhap_jihap_lines
from saju_engines.pattern_conditions import natal_condition_input
from saju_engines.stem_root import (
    STEM_ROOT_LINE_PREFIX,
    STEM_ROOT_RULE,
    STEM_ROOT_UNKNOWN_HOUR_RULE,
    natal_stem_roots,
    stem_root_lines,
)
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.constants import STEM_ELEMENT
from saju_shared_types.enums import Stem

_CASE = BirthInput(
    birth_date=date(1980, 11, 22), birth_time="09:40:00", birth_place_name="서울", gender="male",
)
#: 강의 예시 명식(乙丑 乙酉 丁卯 庚子) — 연주 乙丑 ↔ 시주 庚子 가 떨어진 천합지합.
_FAR_PAIR = BirthInput(
    birth_date=date(1985, 9, 25), birth_time="00:10:00", birth_place_name="서울", gender="male",
)
#: 연주 甲申 ↔ 월주 己巳 — 붙은 천합지합.
_ADJACENT_PAIR = BirthInput(
    birth_date=date(2004, 5, 20), birth_time="12:00:00", birth_place_name="서울", gender="male",
)


def _pillars(
    year: str, month: str, day: str, hour: str | None, void: tuple[str, ...] = (),
) -> SimpleNamespace:
    """간지 두 글자로 만든 대역 기둥 — 판정이 읽는 값(천간·지지·천간 십성·공망)만 가진다."""
    def _p(ganji: str | None) -> SimpleNamespace | None:
        if ganji is None:
            return None
        return SimpleNamespace(stem=ganji[0], branch=ganji[1], stem_ten_god="십성")
    return SimpleNamespace(
        year=_p(year), month=_p(month), day=_p(day), hour=_p(hour), gongmang_branches=list(void),
    )


def _by_pos(pillars: object) -> dict[str, object]:
    return {r.position: r for r in natal_stem_roots(pillars)}


# ── 판정 ──────────────────────────────────────────────────────────────


def test_real_chart_roots_depth_clash_and_void() -> None:
    """실사례 — 庚은 申 본기, 丁은 충·공망인 巳 본기, 己는 여기뿐(얕음)."""
    roots = _by_pos(calculate(_CASE).pillars)
    assert roots["year"].grade == "deep"
    assert roots["year"].text == "연간 庚(상관) 뿌리 깊음 — 연지 申 본기"
    assert roots["month"].text == "월간 丁(편인) 뿌리 깊음 — 시지 巳 본기(충 받음·공망)"
    assert roots["hour"].grade == "shallow"
    assert roots["hour"].text == (
        "시간 己(비견) 뿌리 얕음 — 연지 申 여기 · 월지 亥 여기(충 받음) 외 2곳"
    )


def test_day_master_is_not_listed() -> None:
    """일간의 뿌리는 강약 판정이 맡는다 — 연간·월간·시간만 싣는다."""
    assert [r.position for r in natal_stem_roots(calculate(_CASE).pillars)] == [
        "year", "month", "hour",
    ]


def test_rootless_stem_is_marked_none() -> None:
    """네 지지 지장간 어디에도 같은 오행이 없으면 '뿌리 없음'."""
    roots = _by_pos(_pillars("甲子", "丙子", "庚子", "丙子"))
    assert roots["year"].grade == "none"
    assert roots["year"].text == "연간 甲(십성) 뿌리 없음"
    assert roots["month"].grade == "none"


def test_middle_or_residual_only_is_shallow() -> None:
    """중기·여기 뿌리뿐이면 얕은 뿌리 — 壬은 申의 중기, 乙은 辰의 여기."""
    water = _by_pos(_pillars("壬申", "丙午", "庚午", "丙戌"))["year"]
    assert water.grade == "shallow"
    assert water.text == "연간 壬(십성) 뿌리 얕음 — 연지 申 중기"
    wood = _by_pos(_pillars("庚午", "乙酉", "庚辰", "丙子"))["month"]
    assert wood.grade == "shallow"
    assert wood.text == "월간 乙(십성) 뿌리 얕음 — 일지 辰 여기"


def test_two_hidden_stems_of_same_element_count_once_at_higher_tier() -> None:
    """午에는 丙·丁이 함께 있다 — 한 자리로 세고 위계가 높은 본기로 적는다."""
    root = _by_pos(_pillars("丙午", "庚子", "庚辰", "庚辰"))["year"]
    assert [(s.branch, s.depth) for s in root.sites] == [("午", "main")]


def test_only_deepest_tier_is_shown_and_capped_at_two() -> None:
    """본기 뿌리가 있으면 중기·여기 자리는 줄에서 빼고, 같은 위계는 둘까지만 적는다."""
    root = _by_pos(_pillars("庚申", "庚申", "庚申", "庚巳"))["year"]
    assert len(root.sites) == 4  # 申 본기 셋 + 巳 중기
    assert root.text == "연간 庚(십성) 뿌리 깊음 — 연지 申 본기 · 월지 申 본기 외 1곳"


def test_clash_and_void_marks_do_not_remove_root() -> None:
    """충을 받거나 공망인 뿌리도 뿌리다 — 표기만 붙는다(일간 통근의 신뢰도 감산과 같은 조건)."""
    root = _by_pos(_pillars("乙丑", "乙酉", "丁卯", "庚子", void=("卯",)))["year"]
    assert root.grade == "deep"
    assert root.text == "연간 乙(십성) 뿌리 깊음 — 일지 卯 본기(충 받음·공망)"


def test_hour_unknown_rootless_is_undetermined() -> None:
    """시주 미상 — 세 기둥에 뿌리가 없어도 '없음'으로 확정하지 않는다."""
    pillars = _pillars("甲子", "丙子", "庚子", None)
    roots = _by_pos(pillars)
    assert set(roots) == {"year", "month"}
    assert roots["year"].grade == "undetermined"
    assert "뿌리 없음" not in roots["year"].text
    assert roots["year"].text == "연간 甲(십성) 뿌리 미확정(세 기둥에는 없음 — 시주 미상)"
    lines = stem_root_lines(pillars)
    assert lines[1] == STEM_ROOT_RULE + STEM_ROOT_UNKNOWN_HOUR_RULE


def test_hour_unknown_with_root_keeps_plain_rule() -> None:
    """시주 미상이어도 세 기둥에서 뿌리가 다 확인되면 미확정 안내를 붙이지 않는다."""
    lines = stem_root_lines(_pillars("庚申", "丙午", "庚子", None))
    assert lines[1] == STEM_ROOT_RULE


def test_no_pillars_gives_no_lines() -> None:
    assert natal_stem_roots(None) == []
    assert stem_root_lines(None) == []


@pytest.mark.parametrize("birth", [
    _CASE, _FAR_PAIR, _ADJACENT_PAIR,
    BirthInput(birth_date=date(1978, 7, 21), birth_time="04:00:00",
               birth_place_name="서울", gender="male"),
    BirthInput(birth_date=date(1992, 2, 3), birth_time="23:10:00",
               birth_place_name="부산", gender="female"),
    BirthInput(birth_date=date(1969, 12, 30), birth_time="15:30:00",
               birth_place_name="서울", gender="female"),
])
def test_rooted_matches_pattern_layer_definition(birth: BirthInput) -> None:
    """뿌리 유무는 구조 패턴 층의 통근 오행(지장간 전체·같은 오행)과 같은 기준이다."""
    result = calculate(birth)
    cond = natal_condition_input(result)
    assert cond is not None
    for root in natal_stem_roots(result.pillars):
        element = str(STEM_ELEMENT[Stem(root.stem)])
        assert (root.grade != "none") == (element in cond.rooted_elements)


# ── 문구 ──────────────────────────────────────────────────────────────


def test_rule_wording_guards() -> None:
    """읽는 법 — 가능성형·단정 금지, 길흉과 시기는 이 줄이 정하지 않는다."""
    assert "단정하지 말 것" in STEM_ROOT_RULE
    assert "용신·기신 역할이" in STEM_ROOT_RULE
    assert "시기는 이 줄로 정하지 말 것" in STEM_ROOT_RULE
    assert "뿌리 없는 것보다는 힘이 있다" in STEM_ROOT_RULE
    for banned in ("반드시", "틀림없이", "무조건", "진열"):
        assert banned not in STEM_ROOT_RULE


# ── 머리말 배선 ────────────────────────────────────────────────────────


def _prefix(birth: BirthInput) -> list[str]:
    result = calculate(birth)
    return serialize_chart_prefix(build_birth_summary(result), build_chart_interpretation(result))


def test_prefix_carries_root_line_between_palace_and_relations() -> None:
    """머리말 — 궁위 줄 뒤·원국 관계 줄 앞에 판정 줄과 읽는 법이 한 번씩 실린다."""
    lines = _prefix(_CASE)
    idx = [i for i, ln in enumerate(lines) if ln.startswith(STEM_ROOT_LINE_PREFIX)]
    assert len(idx) == 1
    assert lines[idx[0] + 1] == STEM_ROOT_RULE
    pillar_idx = next(i for i, ln in enumerate(lines) if ln.startswith("시주 己巳 · 천간 "))
    relation_idx = next(i for i, ln in enumerate(lines) if ln.startswith("원국 관계: "))
    assert pillar_idx < idx[0] < relation_idx


def test_prefix_is_stable_across_calls() -> None:
    """고정 머리말 — 같은 명식이면 바이트가 같다(캐시 조건)."""
    assert _prefix(_CASE) == _prefix(_CASE)


def test_flag_off_removes_both_lines(monkeypatch: pytest.MonkeyPatch) -> None:
    """플래그를 끄면 두 줄만 빠지고 나머지 머리말은 그대로다."""
    on = _prefix(_CASE)
    monkeypatch.setattr(period_v2_config, "STEM_ROOT_NOTE_ENABLED", False)
    off = _prefix(_CASE)
    assert not any("천간의 뿌리" in ln for ln in off)
    assert [ln for ln in on if "천간의 뿌리" not in ln] == off


def test_flag_is_reported_and_on_by_default() -> None:
    assert period_v2_config.active_versions()["stem_root_note_enabled"] is True


# ── 충·형의 기본 결 ────────────────────────────────────────────────────


def test_daewoon_relation_rule_has_clash_punish_texture() -> None:
    """대운–원국 충·형 블록 — 충은 빠르게, 형은 오래. 쌍별 결이 앞서고 합은 말하지 않는다."""
    assert "⑤충은 부딪쳐 움직이는 관계라 변화가 빨리 드러나는 편" in DAEWOON_NATAL_RELATION_RULE
    assert "형은 마찰·조정이 되풀이되며 오래 끄는 편" in DAEWOON_NATAL_RELATION_RULE
    assert "'결'에 빠르기가 적혀 있으면 그 문장을 따를 것" in DAEWOON_NATAL_RELATION_RULE
    assert "합" not in DAEWOON_NATAL_RELATION_RULE.split("⑤", 1)[1]


# ── 천합지합의 자리 거리 ───────────────────────────────────────────────


def test_far_cheonhap_jihap_is_not_called_strong() -> None:
    """떨어진 기둥 쌍 — 거리를 적고 '결속 강한 쌍'으로 부르지 않는다(같은 줄의 합 판정과 맞춤)."""
    lines = cheonhap_jihap_lines(calculate(_FAR_PAIR))
    assert lines == [
        "천합지합: 연주 乙丑 ↔ 시주 庚子 [멀리 떨어짐] — 천간·지지가 함께 합하는 짝이나 "
        "떨어져 있어 묶는 힘이 느슨함(성립 표지일 뿐 길흉 아님)"
    ]


def test_adjacent_cheonhap_jihap_keeps_wording() -> None:
    """붙은 기둥 쌍은 종전 문구 그대로다."""
    lines = cheonhap_jihap_lines(calculate(_ADJACENT_PAIR))
    assert lines == [
        "천합지합: 연주 甲申 ↔ 월주 己巳 — 천간합·지지합 동시 성립(결속 강한 쌍, 성립 표지일 뿐 "
        "길흉 아님)"
    ]
