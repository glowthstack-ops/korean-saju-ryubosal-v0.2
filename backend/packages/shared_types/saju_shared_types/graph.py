"""Event Graph schemas (v2.2 Phase 2, docs/04).

사전(JSON)을 컴파일한 이벤트 후보 그래프의 노드/엣지와, Graph Retrieval의 출력
(EvidenceBundle/EvidencePath)을 정의한다. 그래프는 수천 노드 수준의 인메모리
인접 리스트 탐색을 전제로 한다(그래프 DB 미도입 — docs/04 구현 방침).
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from .events import EventKey

# docs/04 NodeType — 명식/운/관계/판정/이벤트/규칙 노드.
NODE_TYPES = (
    "stem", "branch", "hidden_stem", "ten_god", "element", "palace", "twelve_stage",
    "daewoon", "year_luck", "month_luck", "day_luck",
    "combination", "clash", "punishment", "break", "harm", "self_punishment",
    "void", "duplication", "fuyin", "ganyeo_jidong",
    "yongsin", "huisin", "gisin", "gusin", "strength", "excess_deficiency",
    "event",
    "interpretation_rule", "prohibition_rule",
    # 구조 패턴(2026-12-03, 그래프 1.2.0) — 운영 사전 `structure_patterns.json` 의 구조 1건.
    # `manifests_as` 엣지로 사건에 이어진다. 성립 여부는 그래프가 아니라 엔진이 정한다(검색 입력).
    "structure_pattern",
)

# docs/04 EdgeType.
EDGE_TYPES = (
    "contains", "has_ten_god", "has_element", "has_palace",
    "combines_with", "conflicts_with", "punishes", "generates", "overcomes",
    "activates", "boosts", "weakens", "cancels",
    "is_favorable_for", "is_unfavorable_for",
    "triggers", "manifests_as", "supports", "contradicts", "prohibits_style",
)


class GraphNode(BaseModel):
    """그래프 노드 (docs/04 GraphNode). id 예: 'stem_甲', 'rel_甲己合', 'event_career_change'."""

    id: str
    type: str  # NODE_TYPES 중 하나
    label: str  # 사용자 노출용 한글
    attrs: dict = Field(default_factory=dict)


class GraphEdge(BaseModel):
    """그래프 엣지 (docs/04 GraphEdge). JSON 키 'from'은 Python 예약어라 alias 처리."""

    model_config = ConfigDict(populate_by_name=True)

    from_: str = Field(alias="from")
    to: str
    type: str  # EDGE_TYPES 중 하나
    weight: float | None = None  # triggers 엣지의 base 기여도(0~1)
    modes: list[str] = Field(default_factory=list)  # 합화/합반/합래/합거 등


class EventGraph(BaseModel):
    """컴파일된 이벤트 그래프 스냅샷 (compiled/event_graph_vX.Y.Z.json)."""

    version: str  # semver
    updated_at: str | None = None
    nodes: list[GraphNode] = Field(default_factory=list)
    edges: list[GraphEdge] = Field(default_factory=list)


class EvidencePath(BaseModel):
    """근거 경로 한 줄 (docs/04 EvidencePath).

    nodes는 신호→이벤트 순서의 노드 ID, readable은 사용자/LLM용 한글 표현이다.
    """

    nodes: list[str] = Field(default_factory=list)
    readable: list[str] = Field(default_factory=list)
    weight_sum: float = 0.0


class StructureLayer(BaseModel):
    """운 한 층에서 구조 1건이 달라진 사실 — 엔진 타임라인(`PatternTimeline`)을 옮긴 값."""

    scope: str  # 'daewoon' | 'year' | 'month'
    year: int  # 타임라인 연도(절기 기준 — 절기월 1월은 앞 해 타임라인에 속한다)
    month: str = ""  # 'YYYY-MM'(월 층만)
    text: str  # '세운 丙午 2026년 강화'


class StructureFact(BaseModel):
    """이 명식·이 기간의 구조 패턴 1건 — 그래프 검색 입력(2026-12-03).

    그래프는 '어느 구조가 어느 사건으로 이어지는가'만 안다. 그 구조가 이 명식에서 성립했는지,
    지금 운에서 강해지는지는 엔진(`detect_structure_patterns`·`build_pattern_timeline`)이 정하고
    이 모델로 검색에 넘긴다(절대 원칙 1 — 그래프도 LLM 도 성립을 판정하지 않는다).
    """

    pattern_id: str
    name_ko: str
    natal: bool  # 원국 성립 여부
    strength: float = 0.0  # 원국 성립 강도(정렬용 — 길흉 아님)
    layers: list[StructureLayer] = Field(default_factory=list)  # 변동이 있는 층만


class StructureLink(BaseModel):
    """사건 한 건에 이어진 구조 1건(성립했거나 이 기간 운에서 달라지는 것만)."""

    pattern_id: str
    name_ko: str
    natal: bool
    layers: list[StructureLayer] = Field(default_factory=list)


class EvidenceBundle(BaseModel):
    """이벤트 한 건의 근거 묶음 (docs/04 EvidenceBundle, Retrieval 출력)."""

    event_key: EventKey
    paths: list[EvidencePath] = Field(default_factory=list)
    supports: list[str] = Field(default_factory=list)  # 보조 근거 노드 ID
    contradicts: list[str] = Field(default_factory=list)  # 충돌 근거 노드 ID
    prohibitions: list[str] = Field(default_factory=list)  # 금기 표현 규칙
    interpretation_hints: list[str] = Field(default_factory=list)
    #: 이 명식·이 기간에 성립했거나 달라지는 구조 가운데 이 사건으로 이어진 것(검색에 사실을
    #: 넘겼을 때만 채워진다). `contradicts`·`interpretation_hints` 와 달리 명식마다 다르다.
    structure_links: list[StructureLink] = Field(default_factory=list)
