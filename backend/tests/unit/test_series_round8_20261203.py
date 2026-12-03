"""영상 약 101편 대조(8차) — 질문 라우팅·삼재 질문 답 재료·남의 성향 질문 화법(2026-12-03).

데굴님: "이건 약 100화정도되는 분량의 사주 강의 동영상의 스크립트를 모은거야 … 이전에도 이어진
수차례의 엔진 및 풀이(테마사주, AI채팅상담, 오늘의 운세)에 대한 개선작업을 한단계 더 높은 경지로
이끌 수 있는 내용이라고 생각해." → 정리안에 "다른건 제안대로 진행하고, 4번의 경우 바람기 같은
문장을 정확히 넣는게 나아. 너 또는 상대에게 그런게 있으니 주의해. 같은 형태로 제시하는거지."
(doc/v2_2/EXTERNAL_TEXT_GAP_CHOI_SERIES_20261203.md)

성공 조건
- 회차 주제를 질문 꼴로 바꾼 101문장 가운데 '질문 범위가 넓어요' 안내로 막히던 본인 성향·신살
  보유·삼재·생활 선택 질문이 원국 풀이(또는 관계 영역)로 간다. 종전에 제 주제로 가던 질문은
  그대로다.
- 평서문(답변 문장·사실 진술), 1인칭 표지 없는 '~사람이야?' 후속 질문, 지역 오행 질문, 시점·분야가
  있는 질문은 끌려가지 않는다(반례 — 질문 문자열 1,676개 재생에서 나온 오분류).
- 없는 달("13월")을 말해도 파서가 죽지 않는다.
- 삼재를 직접 물으면 가까운 해에 삼재가 없어도 '올해는 삼재가 아니다 + 지난·다음 삼재 해'가 실리고,
  묻지 않은 질문에는 종전처럼 아무것도 실리지 않는다.
- 남의 성향을 물었는데 그 사람 명식이 없으면 '그분 명식이 있어야' 화법 지시문이 붙고, 본인 질문이나
  상대 명식이 붙은 턴에는 붙지 않는다.

테스트 명식은 가상 생년월일이다(실제 생년월일은 저장소에 두지 않는다).
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from saju_api.services import chat_service
from saju_api.services.manse_service import calculate
from saju_engines import period_v2_config
from saju_engines.counsel_frame import OTHER_PERSON_TRAIT_DIRECTIVE, counsel_style_directives
from saju_engines.query_parser import (
    is_other_person_trait_question,
    is_self_trait_question,
    parse_message,
)
from saju_engines.simple_reading import year_branch_of
from saju_engines.sinsal_direction import (
    SAMJAE_ASKED_ABSENT_INSTRUCTION,
    format_samjae_lines,
    samjae_branches,
)
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.enums import Branch
from saju_shared_types.intent import Domain, QueryType

_FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "series_round8_routing.jsonl"
_ROWS = [json.loads(ln) for ln in _FIXTURE.read_text("utf-8").splitlines() if ln.strip()]
_TODAY = date(2026, 12, 3)
#: 가상 생년월일 — 연지 子(삼재 寅卯辰: 2022~2024·2034~2036) / 연지 卯(삼재 巳午未: 2025~2027).
_NO_SAMJAE_NOW = date(1984, 11, 2)
_SAMJAE_NOW = date(1987, 3, 3)


def _birth(d: date, gender: str = "female") -> BirthInput:
    return BirthInput(
        birth_date=d, birth_time="09:30:00", birth_place_name="서울", gender=gender,
    )


def _first(question: str):
    return parse_message(
        question, _TODAY, birth_year=1990, current_month_label="2026-11",
    ).intents[0]


def _is_bare_overview(it) -> bool:
    return (
        it.query_type is QueryType.FORTUNE_OVERVIEW and it.domain is Domain.GENERAL
        and it.time_range is None and it.event_key is None
    )


# ── ① 라우팅 ─────────────────────────────────────────────────────────────────


def test_fixture_shape() -> None:
    groups = [r["group"] for r in _ROWS]
    assert len(_ROWS) == 101
    assert groups.count("unblocked") == 50 and groups.count("still_broad") == 5


@pytest.mark.parametrize("row", _ROWS, ids=lambda r: r["q"][:24])
def test_series_questions_route_as_recorded(row: dict) -> None:
    """101문장의 첫 조각 분류 — 막히던 50문장은 풀리고, 나머지 51문장은 종전 값 그대로다."""
    it = _first(row["q"])
    assert it.query_type.value == row["query_type"], row["q"]
    assert it.domain.value == row["domain"], row["q"]
    assert (it.event_key.value if it.event_key else None) == row["event"], row["q"]
    if row["group"] == "unblocked":
        assert not _is_bare_overview(it)


@pytest.mark.parametrize("question", [
    "저는 기가 센 사주인가요?",
    "제 숨겨진 매력이 뭔가요?",
    "화개살이 있다는데 어떻게 쓰면 되나요?",
    "저는 오행이 다 있는데 그러면 뭐가 좋은가요?",
    "저는 혼자 사는 게 나을까요?",
    "우울에 잘 빠지는 편이야?",
])
def test_self_trait_questions_are_recognised(question: str) -> None:
    assert is_self_trait_question(question)
    assert _first(question).query_type is QueryType.CHART_ANALYSIS


@pytest.mark.parametrize("sentence", [
    # 평서문 — 답변 문장·사실 진술은 질문이 아니다
    "반드시 끝까지 해내는 편이에요.",
    "내가 보기엔 성실한 편이야",
    "현침살과 백호살의 기운이 있어요.",
    "巳午방합으로 丙 정인이 묶여 있어요.",
    "좀비가 나타나면 제일 먼저 문밖으로 나서는 사람이에요",
    # 1인칭 표지 없는 '~사람/~형' — 앞 답을 잇는 후속 질문·사업 유형 되물음
    "주변에 있는 사람이야 아니면 완전히 새로운 사람이야?",
    "제품형인지 서비스형인지 궁금해요",
    # 지역 오행 — 본인 명식을 가리키는 말이 없다
    "지역 오행은 봐줄 수 있나요?",
    "창원 성산구의 오행은 뭐야?",
])
def test_non_questions_and_other_topics_are_not_pulled_in(sentence: str) -> None:
    assert not is_self_trait_question(sentence)
    assert _first(sentence).query_type is not QueryType.CHART_ANALYSIS


@pytest.mark.parametrize(("question", "query_type", "domain"), [
    ("제 사주에 올해 이직운 있나요", QueryType.DOMAIN_ANALYSIS, Domain.CAREER),
    ("올해 제 사주 좀 봐 주세요", QueryType.FORTUNE_OVERVIEW, Domain.GENERAL),
    ("저는 올해 승진할 사람인가요?", None, Domain.CAREER),
])
def test_questions_with_time_or_field_keep_their_route(question, query_type, domain) -> None:
    """시점·분야가 있으면 성향 꼴이어도 원국 풀이로 올리지 않는다(종합운으로 떨어진 것만 대상)."""
    it = _first(question)
    assert it.domain is domain
    assert it.query_type is not QueryType.CHART_ANALYSIS
    if query_type is not None:
        assert it.query_type is query_type


def test_other_person_questions_go_to_relationship_not_own_chart() -> None:
    for q in ("남편이 바람을 피울 사주인가요?", "제 상사는 왜 그럴까요?"):
        assert is_other_person_trait_question(q) and not is_self_trait_question(q)
        it = _first(q)
        assert it.query_type is QueryType.RELATIONSHIP_ANALYSIS and it.domain is Domain.RELATIONSHIP
    # 사실 진술은 남의 성향 질문이 아니다(대화 정정 흐름을 건드리지 않는다)
    said = "남자친구가 있는 게 아니라 썸 타는 사람이야"
    assert not is_other_person_trait_question(said)
    assert _first(said).query_type is QueryType.FORTUNE_OVERVIEW


def test_invalid_month_does_not_crash_parser() -> None:
    """없는 달은 달로 치지 않는다 — 종전에는 빈 목록의 첫 원소를 읽어 예외가 났다."""
    for q in ("2025년 13월에 입사했어", "0월에 이사해도 될까요?", "13월 운세 알려줘"):
        assert parse_message(q, _TODAY, birth_year=1990).intents


# ── ② 삼재 질문 ──────────────────────────────────────────────────────────────


def test_samjae_flag_only_when_asked() -> None:
    assert _first("저 지금 삼재인가요?").samjae_question is True
    assert _first("삼재인데 큰일을 벌여도 되나요?").query_type is QueryType.CHART_ANALYSIS
    assert _first("올해 이직해도 될까요?").samjae_question is False


def test_samjae_asked_without_hit_year_states_absence_and_adjacent_spans() -> None:
    chart = calculate(_birth(_NO_SAMJAE_NOW, "male"))
    years = [2026, 2027, 2028]
    assert format_samjae_lines(chart, years, current_year=2026) == []  # 묻지 않으면 종전대로 무소음
    lines = format_samjae_lines(chart, years, current_year=2026, asked=True)
    text = "\n".join(lines)
    assert lines[1].startswith("[삼재 여부")
    assert "2026년은 삼재 해가 아니다" in text
    assert "지난 삼재: 2022~2024년" in text and "다음 삼재: 2034~2036년" in text
    # 앞뒤 해는 세운 지지로 셈한 값이다(들삼재 지지 = 그 해의 지지)
    enter = samjae_branches(Branch(chart.pillars.year.branch))[0]
    assert year_branch_of(2022) == enter and year_branch_of(2034) == enter


def test_samjae_asked_with_window_hit_answers_this_year_first() -> None:
    chart = calculate(_birth(_SAMJAE_NOW, "male"))
    lines = format_samjae_lines(chart, [2026, 2027, 2028], current_year=2026, asked=True)
    assert lines[1].startswith("[삼재 흐름")
    assert any("삼재를 직접 물은 질문" in ln and "2026년은 눌삼재" in ln for ln in lines)
    plain = format_samjae_lines(chart, [2026, 2027, 2028], current_year=2026)
    assert not any("삼재를 직접 물은 질문" in ln for ln in plain)
    # 창에 삼재 해가 있지만 올해는 아닌 경우 — 올해가 아니라는 것부터 답하게 한다
    later = format_samjae_lines(
        calculate(_birth(date(1990, 4, 17))), [2026, 2027, 2028], current_year=2026, asked=True,
    )
    assert any("2026년은 삼재 해가 아니다" in ln for ln in later)
    assert any("2028년 들삼재" in ln for ln in later)


def test_chat_samjae_question_carries_answer_material() -> None:
    asked = chat_service.chat(
        _birth(_NO_SAMJAE_NOW, "male"), "저 지금 삼재인가요?", today=_TODAY, dry_run=True,
    )
    text = asked.prompt_preview or ""
    assert asked.status == "dry_run"
    assert "[삼재 여부" in text and SAMJAE_ASKED_ABSENT_INSTRUCTION in text
    assert "[삼재 지침]" not in text  # 삼재 해 서술 지침은 삼재 해가 있을 때의 것이다
    other = chat_service.chat(
        _birth(_NO_SAMJAE_NOW, "male"), "올해 이직해도 될까요?", today=_TODAY, dry_run=True,
    ).prompt_preview or ""
    assert "[삼재 여부" not in other and SAMJAE_ASKED_ABSENT_INSTRUCTION not in other


# ── ③ 남의 성향 질문 화법 ────────────────────────────────────────────────────


def test_other_person_directive_is_opt_in() -> None:
    q = "남편이 바람을 피울 사주인가요?"
    assert OTHER_PERSON_TRAIT_DIRECTIVE in counsel_style_directives(
        q, domain="relationship", other_person=True,
    )
    assert OTHER_PERSON_TRAIT_DIRECTIVE not in counsel_style_directives(q, domain="relationship")
    # 주의형 — 낱말은 그대로 쓰되 결과를 확정하지 않는다(데굴님 2026-12-03)
    assert "바람기" in OTHER_PERSON_TRAIT_DIRECTIVE and "주의하라" in OTHER_PERSON_TRAIT_DIRECTIVE
    assert "확정하지 않는다" in OTHER_PERSON_TRAIT_DIRECTIVE


def test_chat_other_person_question_without_their_chart(monkeypatch) -> None:
    birth = _birth(date(1990, 4, 17))
    alone = chat_service.chat(
        birth, "남편이 바람을 피울 사주인가요?", today=_TODAY, dry_run=True,
    )
    assert alone.status == "dry_run"
    assert OTHER_PERSON_TRAIT_DIRECTIVE in (alone.prompt_preview or "")
    own = chat_service.chat(
        birth, "저는 바람기가 있는 사주인가요?", today=_TODAY, dry_run=True,
    ).prompt_preview or ""
    assert OTHER_PERSON_TRAIT_DIRECTIVE not in own
    paired = chat_service.chat(
        birth, "남편이 바람을 피울 사주인가요?", today=_TODAY, dry_run=True,
        partner_birth=_birth(date(1988, 9, 9), "male"), partner_label="남편",
    ).prompt_preview or ""
    assert OTHER_PERSON_TRAIT_DIRECTIVE not in paired
    monkeypatch.setattr(period_v2_config, "COUNSEL_FRAME_ENABLED", False)
    off = chat_service.chat(
        birth, "남편이 바람을 피울 사주인가요?", today=_TODAY, dry_run=True,
    ).prompt_preview or ""
    assert OTHER_PERSON_TRAIT_DIRECTIVE not in off


# ── ④ 그래프 명식 층 — 사건에 이어진 구조(그래프 1.2.0) ──────────────────────
# 데굴님: "6번의 그래프의 경우에는 좀더 고도화해서 제대로 활용할 방법은 없는지 추가 검토해보고,
# 진행해." (doc/v2_2/REVIEW_EVENT_GRAPH_AUDIT_20261203.md §6)
#
# 성공 조건
# - 그래프에 운영 구조 패턴 사전의 구조가 노드로 들어가고 '구조 → 사건' 엣지가 사전의 영역
#   값과 같다.
# - 검색에 구조 사실을 넘기면 이 명식에서 성립했거나 이 기간 운에서 달라지는 구조만 사건에 붙는다.
#   사실에 없는 구조는 그래프에 엣지가 있어도 붙지 않는다(반례). 사실을 넘기지 않으면 종전과 같다.
# - 문구는 고른 후보 기간에 걸친 층만 싣는다(다른 달·지난 해의 변동을 끌어오지 않는다).
# - 채팅 입력의 [근거 경로]에서 명식과 무관하던 '해석 힌트'·'반대 근거' 줄이 빠지고, '이어진 구조'
#   줄은 명식이 다르면 달라진다.


def _graph_index():
    from saju_engines import GraphIndex, load_event_graph
    from saju_engines.graph_builder import GRAPH_VERSION

    backend = Path(__file__).resolve().parents[2]
    return GraphIndex(load_event_graph(backend / "compiled" / f"event_graph_v{GRAPH_VERSION}.json"))


def test_graph_carries_operational_structure_patterns() -> None:
    from saju_shared_types.event_taxonomy_v2 import EVENT_KO

    backend = Path(__file__).resolve().parents[2]
    raw = json.loads((backend / "dictionaries" / "structure_patterns.json").read_text("utf-8"))
    idx = _graph_index()
    pattern_nodes = {n.id for n in idx.graph.nodes if n.type == "structure_pattern"}
    assert pattern_nodes == {f"pattern_{p['pattern_id']}" for p in raw["patterns"]}
    valid = {f"event_{k}" for k in EVENT_KO}
    edges = [e for e in idx.graph.edges if e.type == "manifests_as"]
    assert edges and all(e.from_ in pattern_nodes and e.to in valid for e in edges)
    by_id = {p["pattern_id"]: set(p["domain_hints"]) for p in raw["patterns"]}
    for e in edges:
        assert e.to.removeprefix("event_") in by_id[e.from_.removeprefix("pattern_")]


def test_structure_links_need_engine_facts() -> None:
    from saju_shared_types.events import EventKey
    from saju_shared_types.graph import StructureFact, StructureLayer

    idx = _graph_index()
    key = EventKey.CAREER_CHANGE
    plain = idx.retrieve([key])[0]
    assert plain.structure_links == [] and plain.supports == []  # 사실 없이는 정적 층만
    linked_ids = {
        e.from_.removeprefix("pattern_") for e in idx.in_edges[f"event_{key}"]
        if e.type == "manifests_as"
    }
    assert "GWANDA_SINYAK" in linked_ids and "SIKSIN_SAENGJAE" not in linked_ids
    facts = {
        "GWANDA_SINYAK": StructureFact(
            pattern_id="GWANDA_SINYAK", name_ko="관다신약", natal=True, strength=0.7,
            layers=[
                StructureLayer(scope="year", year=2026, text="세운 丙午 2026년 강화"),
                StructureLayer(
                    scope="month", year=2026, month="2026-11", text="월운 2026-11 己亥 강화",
                ),
                StructureLayer(
                    scope="month", year=2026, month="2026-05", text="월운 2026-05 癸巳 완화",
                ),
            ],
        ),
        # 이 사건과 엣지가 없는 구조 — 성립했어도 붙지 않는다
        "SIKSIN_SAENGJAE": StructureFact(
            pattern_id="SIKSIN_SAENGJAE", name_ko="식신생재", natal=True, strength=0.9,
        ),
        # 원국 미성립이고 변동도 없는 구조 — 사실로 넘어와도 붙지 않는다
        "CHILSAL_GYEOK": StructureFact(pattern_id="CHILSAL_GYEOK", name_ko="칠살격", natal=False),
    }
    bundle = idx.retrieve([key], facts=facts)[0]
    assert [ln.pattern_id for ln in bundle.structure_links] == ["GWANDA_SINYAK"]

    from saju_engines.graph_retrieval import render_structure_links

    text = render_structure_links(bundle.structure_links, ["2026-11"])
    assert text == ["관다신약(원국 성립 · 세운 丙午 2026년 강화 · 월운 2026-11 己亥 강화)"]
    # 다른 해를 물으면 그 해의 층이 없으므로 원국 성립만 남는다
    assert render_structure_links(bundle.structure_links, ["2028"]) == ["관다신약(원국 성립)"]
    # 절기월 1월은 앞 해 타임라인에 속한다 — 2027-01 후보에는 2026년 세운 층이 걸린다
    assert "세운 丙午 2026년 강화" in render_structure_links(bundle.structure_links, ["2027-01"])[0]


def test_structure_facts_follow_engine_timeline() -> None:
    from saju_api.services.manse_service import pattern_timeline
    from saju_engines.graph_retrieval import structure_facts
    from saju_engines.structure_patterns import detect_structure_patterns

    birth = _birth(date(1990, 4, 17))
    natal = detect_structure_patterns(calculate(birth))
    timeline = pattern_timeline(birth, 2026)
    facts = structure_facts(natal, [timeline])
    assert {p.pattern_id for p in natal} <= set(facts)
    for row in timeline.rows:
        changed = [
            c for c in (row.daewoon, row.year, *row.months)
            if c is not None and c.status != "unchanged"
        ]
        if not row.natal_established and not changed:
            assert row.pattern_id not in facts  # 성립도 변동도 없으면 사실이 아니다
        if changed:
            assert len(facts[row.pattern_id].layers) == len(changed)
            assert facts[row.pattern_id].natal is row.natal_established


def test_chat_evidence_block_is_chart_specific() -> None:
    q = "올해 이직해도 될까요?"

    def block(d: date, gender: str) -> str:
        res = chat_service.chat(_birth(d, gender), q, today=_TODAY, dry_run=True)
        text = res.prompt_preview or ""
        start = text.index("[근거 경로]")
        return text[start:text.index("[지시]", start)]

    a, b = block(date(1990, 4, 17), "female"), block(_NO_SAMJAE_NOW, "male")
    for text in (a, b):
        assert "해석 힌트" not in text and "반대 근거" not in text and "보조 근거" not in text
        assert "이어진 구조: " in text and "'이어진 구조' 읽는 법" in text

    def links(text: str) -> list[str]:
        return [ln for ln in text.splitlines() if "이어진 구조: " in ln]

    assert links(a) != links(b)  # 종전 힌트 줄은 두 명식에서 글자까지 같았다
    # 질문 창(올해) 밖의 해가 층으로 끌려오지 않는다
    assert "2023년" not in "\n".join(links(a)) and "2025년" not in "\n".join(links(a))


# ── ⑤ 말맛 사전 새 조건(8차 C2~C9) ───────────────────────────────────────────
# 성공 조건
# - 새 조건은 모두 엔진 값(일지·월지·연지 본기 십성, 간여지동 판정, 일주 12운성, 시지, 기준일
#   대운·세운 글자, 용신 모델, 두 사람의 기둥·오행 과다·없음)만 읽는다.
# - 조건 낱개마다 실제 명식에서 한 번은 성립한다(6차 교훈 — 표기가 엇갈려 죽은 조건을 잡는다.
#   실제로 `yongkind:` 가 용신 최종값을 속성으로 읽어 300명식에서 0건이었다).
# - 서로 배타인 조건(`daymonth`·`stage`·`hourband`)은 한 명식에서 하나만 성립하고, 사실이 없으면
#   (시주 미상·기준일 없음) 성립하지 않는다(반례).

_NEW_ATOMS: tuple[str, ...] = (
    "daymonth:same", "daymonth:gen", "daymonth:ctrl",
    "ganyeo:many", "ganyeo:木", "ganyeo:火", "ganyeo:土", "ganyeo:金", "ganyeo:水",
    "stage:성장기", "stage:왕성기", "stage:쇠퇴기", "stage:재생기",
    "hourband:밤", "hourband:새벽", "hourband:낮", "hourband:저녁",
    "luckel:木", "luckel:火", "luckel:土", "luckel:金", "luckel:水",
    "yongkind:억부", "yongkind:조후", "yongkind:통관", "yongkind:종",
    "onlyhour:비겁", "onlyhour:식상", "onlyhour:재성", "onlyhour:관성", "onlyhour:인성",
    "yeargod:비겁", "yeargod:식상", "yeargod:재성", "yeargod:관성", "yeargod:인성",
)
_NEW_PAIR_ATOMS: tuple[str, ...] = (
    "samepillar", "mirror:month", "mirror:year", "fit:채움", "fit:맞섬", "fit:같은쏠림",
    "lackboth:木", "lackboth:火", "lackboth:土", "lackboth:金", "lackboth:水",
)


def _random_charts(n: int, seed: int) -> list:
    import random
    from datetime import timedelta

    rng = random.Random(seed)
    out = []
    while len(out) < n:
        d = date(1950, 1, 1) + timedelta(days=rng.randrange(365 * 60))
        birth = BirthInput(
            birth_date=d, birth_time=f"{rng.randrange(24):02d}:{rng.randrange(60):02d}:00",
            birth_place_name="서울", gender=rng.choice(["female", "male"]),
        )
        try:
            out.append(calculate(birth))
        except ValueError:
            continue
    return out


def test_stage_groups_match_dictionary() -> None:
    from saju_engines import scene_bank as sb

    backend = Path(__file__).resolve().parents[2]
    raw = json.loads(
        (backend / "dictionaries" / "common" / "twelve_unseong_groups.json").read_text("utf-8")
    )
    assert {k: v["group"] for k, v in raw["stages"].items()} == sb.STAGE_GROUP


def test_new_single_conditions_hold_on_real_charts() -> None:
    from saju_engines import scene_bank as sb

    for atom in _NEW_ATOMS:
        assert sb.WHEN_RE.match(atom), atom
    hits = dict.fromkeys(_NEW_ATOMS, 0)
    # 火 는 2026년 세운(丙午)이라 늘 걸린다 — 다른 오행도 걸리도록 기준일을 둘 쓴다.
    for today in (_TODAY, date(2032, 6, 1)):
        for chart in _random_charts(200, seed=20261203):
            facts = sb.chart_facts(
                chart, luck_groups=sb.current_luck_groups(chart, today),
                luck_elements=sb.current_luck_elements(chart, today),
            )
            assert facts is not None
            held = [a for a in _NEW_ATOMS if sb.when_holds(a, facts)]
            for a in held:
                hits[a] += 1
            for kind in ("daymonth", "stage", "hourband", "yongkind"):
                assert sum(1 for a in held if a.startswith(kind + ":")) <= 1, (kind, held)
            assert sum(1 for a in held if a.startswith("daymonth:")) == 1  # 셋 중 하나는 반드시
    assert sorted(a for a, n in hits.items() if n == 0) == []


def test_new_conditions_need_their_facts() -> None:
    from saju_engines import scene_bank as sb

    chart = calculate(_birth(date(1990, 4, 17)))  # 壬子 일주(간여지동 水 · 제왕) · 辰시
    facts = sb.chart_facts(chart)
    assert facts is not None
    assert sb.when_holds("ganyeo:水", facts) and not sb.when_holds("ganyeo:火", facts)
    assert sb.when_holds("stage:왕성기", facts) and not sb.when_holds("stage:재생기", facts)
    assert facts.hour_branch == "辰"  # 09:30 서울 — 진태양시 보정으로 辰시
    assert sb.when_holds("hourband:새벽", facts) and not sb.when_holds("hourband:낮", facts)
    assert facts.yong_kind == "억부" and not sb.when_holds("yongkind:조후", facts)
    # 기준일을 넘기지 않으면 운 조건은 성립하지 않는다
    assert not any(sb.when_holds(f"luckel:{e}", facts) for e in "木火土金水")
    with_luck = sb.chart_facts(chart, luck_elements=sb.current_luck_elements(chart, _TODAY))
    assert with_luck is not None and sb.when_holds("luckel:火", with_luck)  # 2026년 세운 丙午
    # 시주 미상이면 시지·시주 조건은 성립하지 않는다
    no_hour = calculate(BirthInput(
        birth_date=date(1990, 4, 17), birth_time=None, birth_place_name="서울", gender="female",
    ))
    nf = sb.chart_facts(no_hour)
    assert nf is not None and not nf.hour_known
    hour_atoms = [a for a in _NEW_ATOMS if a.startswith(("hourband", "onlyhour"))]
    assert not any(sb.when_holds(a, nf) for a in hour_atoms)


def test_new_pair_conditions_hold_on_real_charts() -> None:
    from saju_engines import pair_bank as pb

    for atom in _NEW_PAIR_ATOMS:
        assert pb.PAIR_WHEN_RE.match(atom), atom
    charts = _random_charts(240, seed=7)
    hits = dict.fromkeys(_NEW_PAIR_ATOMS, 0)
    for a, b in zip(charts[::2], charts[1::2], strict=True):
        facts = pb.pair_facts(a, b)
        assert facts is not None
        for atom in _NEW_PAIR_ATOMS:
            if pb.pair_when_holds(atom, facts):
                hits[atom] += 1
                assert pb.pair_when_label(atom, facts)
    assert sorted(a for a, n in hits.items() if n == 0) == []
    # 같은 사람 둘 — 같은 기둥·같은 쏠림은 성립하고, 채움은 성립하지 않는다(없는 오행이 같다)
    same = pb.pair_facts(charts[0], charts[0])
    assert same is not None and pb.pair_when_holds("samepillar", same)
    assert not pb.pair_when_holds("fit:채움", same)


# ── ⑥ 문구 단계 조건(지금 운의 역할·운이 일지를 충)과 신강·신약 화법 ─────────────────────────────


def test_now_luck_role_and_clash_conditions() -> None:
    """`luckrole:`·`luckclash` — 엔진 용희기구한 배정과 기준일 대운·세운 지지만 읽는다."""
    from saju_engines import scene_bank as sb

    for atom in ("luckrole:용신", "luckrole:기신", "luckclash"):
        assert sb.WHEN_RE.match(atom), atom
    hits = {"luckrole:용신": 0, "luckrole:기신": 0, "luckclash": 0}
    for chart in _random_charts(120, seed=20261203):
        bare = sb.chart_facts(chart)
        assert bare is not None
        # 기준일을 넘기지 않으면 지금 운 조건은 모두 불성립
        assert not any(sb.when_holds(a, bare) for a in hits)
        facts = sb.chart_facts(
            chart, luck_elements=sb.current_luck_elements(chart, _TODAY),
            luck_branches=sb.current_luck_branches(chart, _TODAY),
        )
        assert facts is not None
        for a in hits:
            if sb.when_holds(a, facts):
                hits[a] += 1
        # 역할 판정은 엔진의 용신 결과 그대로다
        final = chart.yongsin_analysis.final if chart.yongsin_analysis else None
        if isinstance(final, dict) and final.get("yongsin"):
            expected = final["yongsin"] in facts.luck_elements
            assert sb.when_holds("luckrole:용신", facts) == expected
    assert all(n > 0 for n in hits.values()), hits


def test_luckclash_reads_day_branch() -> None:
    from saju_engines import scene_bank as sb

    chart = calculate(_birth(date(1990, 4, 17)))  # 壬子 일주 — 2026년 세운 午 가 子 를 충
    facts = sb.chart_facts(
        chart, luck_branches=sb.current_luck_branches(chart, _TODAY),
    )
    assert facts is not None and "午" in facts.luck_branches
    assert sb.when_holds("luckclash", facts)
    assert sb.atom_label("luckclash") == "지금 대운·세운 지지가 일지를 충"
    assert sb.atom_label("luckrole:기신") == "지금 대운·세운에 기신 오행"
    assert sb.atom_label("daymonth:ctrl") == "일지·월지 십성군이 서로 극함"


def test_now_luck_lines_lint_like_luck() -> None:
    """지금 운 조건 줄은 '지금·요즘'으로 때를 밝히고 오늘의 운세에 쓰지 않는다(`luck:` 과 같게)."""
    from saju_engines.dictionaries import _is_now_luck_when

    assert _is_now_luck_when("luckrole:기신")
    assert _is_now_luck_when("element:金:absent+luckel:金")
    assert _is_now_luck_when("luckclash")
    assert not _is_now_luck_when("yongkind:조후")
    assert not _is_now_luck_when("daymonth:ctrl")


def test_strength_style_directive_opt_in() -> None:
    from saju_engines.counsel_frame import (
        STRONG_SIDE_STYLE_DIRECTIVE,
        WEAK_SIDE_STYLE_DIRECTIVE,
    )

    q = "올해 이직해도 될까요?"
    assert STRONG_SIDE_STYLE_DIRECTIVE in counsel_style_directives(
        q, domain="career", strength_side="strong",
    )
    assert WEAK_SIDE_STYLE_DIRECTIVE in counsel_style_directives(
        q, domain="career", strength_side="weak",
    )
    plain = counsel_style_directives(q, domain="career")
    assert STRONG_SIDE_STYLE_DIRECTIVE not in plain and WEAK_SIDE_STYLE_DIRECTIVE not in plain
    assert counsel_style_directives(q, domain="career", strength_side="balanced") == plain
    # 건강 질문·남의 성향 질문에는 붙이지 않는다
    assert counsel_style_directives(
        "요즘 아픈데 괜찮을까요?", domain="health", strength_side="weak",
    ) == []
    other = counsel_style_directives(
        "남편은 왜 그럴까요?", domain="relationship", other_person=True, strength_side="weak",
    )
    assert OTHER_PERSON_TRAIT_DIRECTIVE in other and WEAK_SIDE_STYLE_DIRECTIVE not in other
    # '답 끝에' 를 요구하지 않는다(답 마무리 소유자는 시스템 규칙 8 하나)
    for text in (STRONG_SIDE_STYLE_DIRECTIVE, WEAK_SIDE_STYLE_DIRECTIVE):
        assert "말미" not in text and "끝에" not in text


# ── ⑦ 바람기를 콕 집어 물은 질문 — 그 줄을 먼저 고른다(2026-12-03 8차) ─────────────────


def test_infidelity_question_picks_caution_lines_first() -> None:
    """바람기 질문이면 곁들임 블록이 '바람기·한눈' 줄을 가장 먼저 싣는다(데굴님 결정 4)."""
    from saju_engines import scene_bank as sb
    assert sb.focus_words_for("제 연애 스타일과 바람기가 궁금해요") == sb.INFIDELITY_FOCUS
    assert sb.focus_words_for("남편이 바람 피울까요?") == sb.INFIDELITY_FOCUS
    # '바람'만 든 말(소망)은 잡지 않는다
    assert sb.focus_words_for("올해 바람이 있다면 이직이에요") == ()
    found = 0
    for d in ("1990-04-17", "1985-03-02", "1979-11-23", "1992-07-08", "1988-01-30"):
        chart = calculate(_birth(date.fromisoformat(d)))
        pool = [
            it for it in sb.matched_items(chart, {"love", "family", "fight"})
            if it["kind"] != "tease" and any(w in it["text"] for w in sb.INFIDELITY_FOCUS)
        ]
        lines = sb.scene_aside_block(
            chart, {"love", "family", "fight"}, focus=sb.INFIDELITY_FOCUS, seed=11,
        )
        if pool:
            found += 1
            others = [ln for ln in lines if ln.startswith("- ") and "놀림(" not in ln]
            assert others and any(w in others[0] for w in sb.INFIDELITY_FOCUS), (d, others[:2])
    assert found >= 1
