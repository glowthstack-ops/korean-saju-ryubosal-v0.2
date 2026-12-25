"""십성 자리 층(2026-12-25) — 같은 십성도 천간에 있느냐 지지에 있느냐로 나타나는 모습이 다르다.

글에 적힌 8칸(천간 정관·상관·겁재·재성 / 지지 재성·정인·상관·관성)을 원국 글자에 붙여 싣는다.
자리 기준은 기존 '드러난 글자'(연·월·시 천간 + 네 지지 본기)이고 문구는 사전에서 고른다(점수·판정
불변).

반례가 있는 단언만 둔다.
"""

from __future__ import annotations

import copy
import inspect
import json
from datetime import date, time
from pathlib import Path

import pytest

from saju_api.services import chat_service, report_service
from saju_api.services.manse_service import calculate
from saju_engines import period_v2_config
from saju_engines import ten_god_position as P
from saju_engines.dictionaries import TenGodPositionTextFile, _lint_ten_god_position_text
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.manse_result import ManseV2Result

_DICT = (
    Path(__file__).resolve().parents[2]
    / "dictionaries" / "interpretations" / "ten_god_position_text.json"
)
_TODAY = date(2026, 12, 25)
_HEAD = "[십성이 놓인 자리 — 천간은 겉으로 드러나는 모습, 지지는 안에서 작동하는 모습"

# 丙寅 甲午 丁未 庚戌 — 천간 겁재(연간 丙)·천간 재성(시간 庚) / 지지 정인(연지 寅)·지지 상관
# (시지 戌). 월간 甲은 정인이지만 천간이라 줄이 없다(정인 줄은 지지 칸뿐).
_A = BirthInput(
    birth_date=date(1986, 7, 2), birth_time=time(21, 30), birth_place_name="서울", gender="male",
)
# 庚申 丁亥 己亥 己巳 — 상관이 천간(연간 庚)과 지지(연지 申)에 다 있고, 재성은 지지 두 자리(亥·亥).
# 시간 己는 비견이라 겁재 줄이 없다.
_B = BirthInput(
    birth_date=date(1980, 11, 22), birth_time=time(9, 40), birth_place_name="서울", gender="male",
)
# 辛酉 辛卯 乙未 丁丑 — 천간 辛은 편관이라 정관 줄이 없고, 연지 酉(편관)는 지지 관성 줄에 든다.
# 시간 丁은 식신이라 상관 줄이 없다.
_C = BirthInput(
    birth_date=date(1981, 3, 18), birth_time=time(3, 30), birth_place_name="서울",
    gender="female",
)
_B_UNKNOWN_HOUR = BirthInput(
    birth_date=date(1980, 11, 22), birth_time=None, birth_place_name="서울", gender="male",
)


def _raw() -> dict:
    data: dict = json.loads(_DICT.read_text("utf-8"))
    return data


@pytest.fixture(scope="module")
def chart_a() -> ManseV2Result:
    return calculate(_A)


@pytest.fixture(scope="module")
def chart_b() -> ManseV2Result:
    return calculate(_B)


@pytest.fixture(scope="module")
def chart_c() -> ManseV2Result:
    return calculate(_C)


def _facts(result: ManseV2Result) -> dict[str, tuple[str, ...]]:
    return {f.label: f.spots for f in P.position_facts(result)}


# ── 사전 ──────────────────────────────────────────────────────────────────────


def test_dictionary_passes_lint_and_covers_eight_cells() -> None:
    file = TenGodPositionTextFile.model_validate(_raw())
    assert _lint_ten_god_position_text(file) == []
    assert [(it.position, tuple(it.ten_gods)) for it in file.items] == [
        ("stem", ("정관",)), ("stem", ("상관",)), ("stem", ("겁재",)), ("stem", ("정재", "편재")),
        ("branch", ("정재", "편재")), ("branch", ("정인",)), ("branch", ("상관",)),
        ("branch", ("정관", "편관")),
    ]


@pytest.mark.parametrize(
    ("index", "field", "value", "needle"),
    [
        # 정관 줄을 편관에 넓히면 8칸이 어긋난다(글에 적힌 십성만).
        (0, "tenGods", ["정관", "편관"], "8칸을 한 번씩"),
        # 십성과 십성군이 어긋나면 주제 질문에 엉뚱한 줄이 실린다.
        (1, "group", "관성", "group '관성' 에 속하지 않는다"),
        # 원문의 '좋은/안 좋은' 표지는 싣지 않는다 — 길흉은 용신·기신 역할이 정한다.
        (4, "text", "안에 숨겨진 재물이라 좋은 자리이고 지키기 쉬운 편이다.", "'좋은'"),
        # 절반 가까운 명식이 해당하는 조건이라 결과로 확정하지 않는다.
        (7, "text", "직접 일해야 하는 환경이 깔려 있어 일하는 것이 팔자가 되기 쉽다.", "'팔자'"),
        (2, "text", "경쟁심이 얼굴과 태도에 드러나서 질투심이 아주 심하다.", "가능성형 어미"),
    ],
)
def test_lint_rejects_widened_cells_verdict_words_and_assertive_endings(
    index: int, field: str, value: object, needle: str,
) -> None:
    raw = copy.deepcopy(_raw())
    raw["items"][index][field] = value
    errors = _lint_ten_god_position_text(TenGodPositionTextFile.model_validate(raw))
    assert any(needle in e for e in errors), errors


# ── 판정 ──────────────────────────────────────────────────────────────────────


def test_facts_follow_stem_and_branch_main_ten_gods(
    chart_a: ManseV2Result, chart_b: ManseV2Result, chart_c: ManseV2Result,
) -> None:
    assert _facts(chart_a) == {
        "천간에 드러난 겁재": ("연간 丙(겁재)",),
        "천간에 드러난 재성": ("시간 庚(정재)",),
        "지지에 놓인 정인": ("연지 寅(정인)",),
        "지지에 놓인 상관": ("시지 戌(상관)",),
    }
    # 같은 십성이 천간과 지지에 다 있으면 두 칸이 따로 선다. 한 칸의 글자 둘은 한 줄에 모은다.
    assert _facts(chart_b) == {
        "천간에 드러난 상관": ("연간 庚(상관)",),
        "지지에 놓인 재성": ("월지 亥(정재)", "일지 亥(정재)"),
        "지지에 놓인 정인": ("시지 巳(정인)",),
        "지지에 놓인 상관": ("연지 申(상관)",),
    }
    assert _facts(chart_c) == {
        "지지에 놓인 재성": ("일지 未(편재)", "시지 丑(편재)"),
        "지지에 놓인 관성": ("연지 酉(편관)",),
    }


def test_cells_are_not_widened_to_the_paired_ten_god(
    chart_a: ManseV2Result, chart_b: ManseV2Result, chart_c: ManseV2Result,
) -> None:
    # 천간 편관(辛·辛)은 정관 줄을 만들지 않는다 — 지지 편관은 관성 칸이라 선다(위 테스트).
    assert chart_c.pillars is not None
    assert str(chart_c.pillars.year.stem_ten_god) == "편관"
    assert "천간에 드러난 정관" not in _facts(chart_c)
    # 천간 식신(丁)은 상관 줄을, 천간 비견(己)은 겁재 줄을 만들지 않는다.
    assert chart_c.pillars.hour is not None and str(chart_c.pillars.hour.stem_ten_god) == "식신"
    assert "천간에 드러난 상관" not in _facts(chart_c)
    assert chart_b.pillars is not None and chart_b.pillars.hour is not None
    assert str(chart_b.pillars.hour.stem_ten_god) == "비견"
    assert "천간에 드러난 겁재" not in _facts(chart_b)
    # 천간 정인(월간 甲)은 줄이 없다 — 정인 칸은 지지뿐이다(지지 寅 한 자리만 실린다).
    assert chart_a.pillars is not None and str(chart_a.pillars.month.stem_ten_god) == "정인"
    assert _facts(chart_a)["지지에 놓인 정인"] == ("연지 寅(정인)",)


def test_day_stem_is_never_a_spot(chart_a: ManseV2Result) -> None:
    spots = [s for f in P.position_facts(chart_a) for s in f.spots]
    assert spots and not any(s.startswith("일간") for s in spots)


def test_unknown_hour_reads_known_pillars_only() -> None:
    unknown = calculate(_B_UNKNOWN_HOUR)
    facts = _facts(unknown)
    # 확인된 세 기둥의 글자는 그대로 싣고, 시주 자리(시지 巳 정인)는 싣지 않는다.
    assert facts["지지에 놓인 재성"] == ("월지 亥(정재)", "일지 亥(정재)")
    assert "지지에 놓인 정인" not in facts
    assert not any(s.startswith("시") for spots in facts.values() for s in spots)


# ── 블록 ──────────────────────────────────────────────────────────────────────


def _labels(block: list[str]) -> list[str]:
    return [ln.split(" — ")[1].split(":")[0] for ln in block[1:-1]]


def test_block_follows_topic_groups(chart_a: ManseV2Result, chart_b: ManseV2Result) -> None:
    raw = _raw()
    wealth = P.position_block(chart_b, "wealth")
    assert wealth[0] == raw["header"] and wealth[-1] == raw["rule"]
    assert _labels(wealth) == ["지지에 놓인 재성"]
    assert _labels(P.position_block(chart_b, "career")) == [
        "천간에 드러난 상관", "지지에 놓인 상관",
    ]
    # 사업 사건이면 직업 도메인이어도 재성·식상이다.
    assert _labels(P.position_block(chart_b, "career", event_key="business_start")) == [
        "천간에 드러난 상관", "지지에 놓인 재성", "지지에 놓인 상관",
    ]
    assert _labels(P.position_block(chart_b, "education")) == ["지지에 놓인 정인"]
    # 반례 — 관계·건강·이사와 종합 질문은 주제 군이 없어 블록이 없다.
    for domain in ("relationship", "health", "relocation", "general", None):
        assert P.position_block(chart_b, domain) == []
    # 주제 군에 해당 글자가 없으면 블록이 없다(없다고 선언하지 않는다) — A 는 관성·상관 천간 없음,
    # 식상은 지지 상관만.
    assert _labels(P.position_block(chart_a, "career")) == ["지지에 놓인 상관"]


def test_block_all_groups_and_explicit_groups(chart_a: ManseV2Result) -> None:
    every = P.position_block(chart_a, "general", all_groups=True)
    assert _labels(every) == [
        "천간에 드러난 겁재", "천간에 드러난 재성", "지지에 놓인 정인", "지지에 놓인 상관",
    ]
    # 겁재 줄은 주제 표에 비겁이 없어 성향 질문(전부)에서만 실린다.
    for domain in ("wealth", "career", "education"):
        assert "천간에 드러난 겁재" not in _labels(P.position_block(chart_a, domain))
    picked = P.position_block(chart_a, None, groups=("관성", "식상", "재성"))
    assert _labels(picked) == ["천간에 드러난 재성", "지지에 놓인 상관"]
    # 반례 — 모르는 군 이름이 섞이면 블록이 없다.
    assert P.position_block(chart_a, None, groups=("재성", "배우자")) == []


def test_lines_carry_no_verdict_marks(chart_a: ManseV2Result, chart_b: ManseV2Result) -> None:
    for chart in (chart_a, chart_b):
        body = "\n".join(P.position_block(chart, "general", all_groups=True)[1:-1])
        assert body
        for bad in ("좋은", "안 좋", "나쁜", "팔자", "길하", "흉하"):
            assert bad not in body


# ── 배선 ──────────────────────────────────────────────────────────────────────


def test_chat_carries_topic_lines_and_all_lines_for_trait_questions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    wealth = chat_service.chat(_B, "내년 재물운 어때?", _TODAY, dry_run=True).prompt_preview or ""
    assert _HEAD in wealth
    assert "- 월지 亥(정재)·일지 亥(정재) — 지지에 놓인 재성:" in wealth
    assert "천간에 드러난 상관" not in wealth  # 재물 질문에는 재성 줄만
    trait_q = "저는 어떤 사람이에요?"
    trait = chat_service.chat(_B, trait_q, _TODAY, dry_run=True).prompt_preview or ""
    for label in ("천간에 드러난 상관", "지지에 놓인 재성", "지지에 놓인 정인", "지지에 놓인 상관"):
        assert label in trait
    assert trait.count(_HEAD) == 1
    # 반례 — 건강 질문에는 블록이 없다.
    health = chat_service.chat(_B, "내년 건강운은 어때?", _TODAY, dry_run=True).prompt_preview
    assert _HEAD not in (health or "")
    # 끄면 실리지 않는다.
    monkeypatch.setattr(period_v2_config, "TEN_GOD_POSITION_LAYER_ENABLED", False)
    off = chat_service.chat(_B, trait_q, _TODAY, dry_run=True).prompt_preview or ""
    assert _HEAD not in off and "지지에 놓인 재성" not in off


def test_block_is_wired_to_chat_trailing_and_report_natal_sections() -> None:
    assert "position_block(" in inspect.getsource(chat_service)
    source = inspect.getsource(report_service)
    assert "data.ten_god_position_lines(spec.topic)" in source  # 성향 섹션
    assert "None, groups=_ELEMENT_MODE_FULL_SECTION_GROUPS[sid]," in source  # 총운 F-06c
    # 원국 글자만 보는 줄이라 기간 섹션(lecture_block)에는 싣지 않는다.
    assert "ten_god_position_lines" not in inspect.getsource(
        report_service._ReportData.lecture_block
    )


def _bodies(birth: BirthInput, product: str, topic: str | None) -> dict[str, str]:
    from saju_shared_types.intent import SubjectKind, SubjectRef
    from saju_shared_types.report import ReportPeriod, ReportSpec

    spec = ReportSpec(
        product_code=product,
        subjects=[SubjectRef(kind=SubjectKind.SELF, label="본인")],
        topic=topic, period=ReportPeriod(start="2026-12-01", end="2031-12-31"),
    )
    return {c.section_id: c.body_prompt for c in report_service.plan_report(birth, spec, _TODAY)}


def test_theme_report_carries_block_only_in_trait_section(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    wealth = _bodies(_B, "RPT_FOCUS", "wealth")
    assert [sid for sid, body in wealth.items() if _HEAD in body] == ["W-02"]
    assert "- 월지 亥(정재)·일지 亥(정재) — 지지에 놓인 재성:" in wealth["W-02"]
    assert "천간에 드러난 상관" not in wealth["W-02"]
    career = _bodies(_B, "RPT_FOCUS", "career")
    assert [sid for sid, body in career.items() if _HEAD in body] == ["J-02"]
    assert "천간에 드러난 상관" in career["J-02"] and "지지에 놓인 상관" in career["J-02"]
    # 반례 — 관계 주제는 대상 밖이라 어느 섹션에도 없다.
    assert not any(_HEAD in body for body in _bodies(_B, "RPT_FOCUS", "relationship").values())
    # 끄면 실리지 않는다.
    monkeypatch.setattr(period_v2_config, "TEN_GOD_POSITION_LAYER_ENABLED", False)
    assert not any(_HEAD in body for body in _bodies(_B, "RPT_FOCUS", "wealth").values())


def test_full_report_carries_block_only_in_aptitude_section() -> None:
    bodies = _bodies(_C, "RPT_FULL", None)
    assert [sid for sid, body in bodies.items() if _HEAD in body] == ["F-06c"]
    body = bodies["F-06c"]
    assert body.count(_HEAD) == 1
    assert "- 일지 未(편재)·시지 丑(편재) — 지지에 놓인 재성:" in body
    assert "- 연지 酉(편관) — 지지에 놓인 관성:" in body
