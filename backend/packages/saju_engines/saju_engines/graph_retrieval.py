"""인메모리 Graph Retrieval (v2.2 Phase 2 T2.2, docs/04).

전체 검색 금지 — intent의 graphScope(EventKey 목록)에서 **역방향**으로 `triggers`
엣지를 따라 관련 신호 노드만 탐색한다(기본 5-hop 제한). 출력은 EvidenceBundle:
근거 경로(신호→이벤트 정규화) + 충돌 근거 + 금기 표현 규칙 + 해석 힌트 + 이어진 구조.

두 층이 있다(2026-12-03, doc/v2_2/REVIEW_EVENT_GRAPH_AUDIT_20261203.md).
- **정적 층**: 경로·충돌 근거·해석 힌트. 구 규칙 사전에서 왔고 사건 키만 보고 고르므로 누구에게나
  같다 — 이 명식에서 성립하지 않은 조건이 섞여 있어 LLM 입력에는 싣지 않는다(스코어러 경로가 빈
  사건의 폴백 경로만 예외).
- **명식 층**: `structure_links`. 검색에 사실(`StructureFact` — 엔진이 판정한 원국 성립·운 변동)을
  넘기면, 그래프의 '구조 → 사건' 엣지를 따라 이 사건으로 이어진 구조 가운데 **성립했거나 이 기간에
  달라지는 것만** 돌려준다. 성립 판정은 엔진이 하고 그래프는 잇기만 한다.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence

from saju_engines.graph_builder import _norm_event
from saju_shared_types.events import EventKey
from saju_shared_types.graph import (
    EventGraph,
    EvidenceBundle,
    EvidencePath,
    GraphEdge,
    StructureFact,
    StructureLayer,
    StructureLink,
)
from saju_shared_types.structure_patterns import (
    DetectedPattern,
    PatternTimeline,
    PatternTimelineCell,
)

_DEFAULT_MAX_HOPS = 5
#: 사건 한 건에 싣는 '이어진 구조' 상한 — 변동이 있는 구조를 앞에 두고 자른다.
MAX_STRUCTURE_LINKS = 4
#: 구조 한 건에 싣는 운 층 상한(대운 → 세운 → 월운 순).
MAX_LINK_LAYERS = 4
_SCOPE_ORDER = {"daewoon": 0, "year": 1, "month": 2}
# 역방향 탐색에서 신호 쪽으로 거슬러 올라갈 엣지 종류.
_UPSTREAM_EDGE_TYPES = {
    "triggers", "supports", "combines_with", "conflicts_with", "punishes", "activates",
}


class GraphIndex:
    """인접 리스트 기반 그래프 인덱스 — 수천 노드 수준 인메모리 탐색용."""

    def __init__(self, graph: EventGraph) -> None:
        """노드 맵과 in/out 인접 리스트를 구성한다."""
        self.graph = graph
        self.nodes = {n.id: n for n in graph.nodes}
        self.in_edges: dict[str, list[GraphEdge]] = defaultdict(list)
        self.out_edges: dict[str, list[GraphEdge]] = defaultdict(list)
        for e in graph.edges:
            self.in_edges[e.to].append(e)
            self.out_edges[e.from_].append(e)

    def label(self, node_id: str) -> str:
        """노드 라벨(없으면 id 그대로)."""
        node = self.nodes.get(node_id)
        return node.label if node else node_id

    # ── Retrieval ────────────────────────────────────────────────

    def retrieve(
        self,
        graph_scope: list[EventKey],
        max_hops: int = _DEFAULT_MAX_HOPS,
        facts: Mapping[str, StructureFact] | None = None,
    ) -> list[EvidenceBundle]:
        """graphScope의 각 이벤트에 대해 근거 묶음을 추출한다.

        Args:
            graph_scope: intent가 허용한 EventKey 목록(이 외 노드는 탐색하지 않음).
            max_hops: 이벤트로부터의 역방향 최대 깊이.
            facts: 이 명식·이 기간의 구조 사실(`structure_facts`). 주면 사건마다 '이어진 구조'
                (`structure_links`)를 채운다. None 이면 정적 층만 낸다(종전 동작).

        Returns:
            이벤트별 EvidenceBundle 목록(graph_scope 순서 유지).
        """
        return [self._bundle_for(key, max_hops, facts) for key in graph_scope]

    def structure_links(
        self, key: EventKey, facts: Mapping[str, StructureFact]
    ) -> list[StructureLink]:
        """이 사건으로 이어진 구조 가운데 성립했거나 이 기간에 달라지는 것(상한 없음, 정렬됨).

        정렬: 운에서 달라지는 구조 → 원국 성립 강도 → 이름. 상한은 렌더 쪽(`render_structure_links`)
        이 사건의 후보 기간으로 층을 거른 뒤에 건다.
        """
        links: list[tuple[tuple[int, float, str], StructureLink]] = []
        for e in self.in_edges.get(f"event_{key}", []):
            if e.type != "manifests_as":
                continue
            fact = facts.get(e.from_.removeprefix("pattern_"))
            if fact is None or not (fact.natal or fact.layers):
                continue
            links.append((
                (0 if fact.layers else 1, -fact.strength, fact.name_ko),
                StructureLink(
                    pattern_id=fact.pattern_id, name_ko=fact.name_ko, natal=fact.natal,
                    layers=list(fact.layers),
                ),
            ))
        return [link for _, link in sorted(links, key=lambda t: t[0])]

    def _bundle_for(
        self, key: EventKey, max_hops: int, facts: Mapping[str, StructureFact] | None = None,
    ) -> EvidenceBundle:
        event_id = f"event_{key}"
        paths = self._signal_paths(event_id, max_hops)

        prohibitions = [
            self.label(e.from_)
            for e in self.in_edges.get(event_id, [])
            if e.type == "prohibits_style"
        ]
        path_nodes = {nid for p in paths for nid in p.nodes}
        # 보조 근거(`supports`)는 계산하지 않는다 — `supports` 엣지의 출발 노드는 언제나 경로 안에
        # 있어 '경로 밖 노드'로 거르면 22종 사건 전부 0건이었다(2026-12-03 점검). 필드는 호환용.
        supports: list[str] = []
        contradicts = self._contradicting_rules(event_id, key, path_nodes)
        hints = [
            self.label(nid)
            for nid in sorted(path_nodes)
            if self.nodes.get(nid) and self.nodes[nid].type == "interpretation_rule"
        ]
        return EvidenceBundle(
            event_key=key,
            paths=paths,
            supports=supports,
            contradicts=contradicts,
            prohibitions=prohibitions,
            interpretation_hints=hints,
            structure_links=self.structure_links(key, facts) if facts else [],
        )

    def _rule_polarity(self, rule_id: str, key: EventKey) -> str | None:
        """해석 규칙 노드가 이 이벤트에 부여한 candidate polarity(정규화 키 기준)."""
        node = self.nodes.get(rule_id)
        if node is None or node.type != "interpretation_rule":
            return None
        for cand in node.attrs.get("candidates") or []:
            if _norm_event(str(cand.get("event", ""))) == str(key):
                return str(cand.get("polarity") or "") or None
        return None

    def _polarity_weights(self, event_id: str, key: EventKey) -> dict[str, float]:
        """이벤트를 촉발하는 규칙들의 극성별 triggers 가중 합(positive / negative_or_forced)."""
        weights: dict[str, float] = {"positive": 0.0, "negative_or_forced": 0.0}
        for e in self.in_edges.get(event_id, []):
            if e.type != "triggers":
                continue
            pol = self._rule_polarity(e.from_, key)
            if pol in weights:
                weights[pol] += float(e.weight or 0.0) or 1.0
        return weights

    def _contradicting_rules(
        self, event_id: str, key: EventKey, path_nodes: set[str]
    ) -> list[str]:
        """충돌 근거(docs/04 Retrieval 3) — 지배 극성과 **반대 극성**으로 이벤트를 촉발하는 규칙.

        컴파일 그래프에는 `contradicts` 엣지가 없다(빌더가 내지 않는다 — 2026-09-10 사문
        감사에서 이 목록이 항상 비어 LLM 이 상충 신호를 모른 채 서술하던 결함). 그래서
        retrieval 시점에 `triggers` 엣지의 candidate polarity 로 파생한다: 극성별 가중
        합이 큰 쪽(동률이면 positive)을 이 이벤트의 지배 입장으로 보고, 반대 극성
        (positive ↔ negative_or_forced) 규칙을 충돌 근거로 돌려준다. conditional·neutral
        은 어느 쪽의 반대도 아니다. 경로는 모든 규칙을 지나므로 경로 포함 여부로 거르지
        않는다(초판이 그렇게 걸러 전부 비었다).
        """
        del path_nodes  # 경로 포함 여부는 판정 기준이 아니다(설명은 docstring)
        weights = self._polarity_weights(event_id, key)
        if not any(weights.values()):
            return []
        dominant = "negative_or_forced" if (
            weights["negative_or_forced"] > weights["positive"]
        ) else "positive"
        opposite = "positive" if dominant == "negative_or_forced" else "negative_or_forced"
        # interpretation_hints 와 같이 **라벨**(규칙 문장)로 돌려준다 — LLM 프롬프트에
        # 그대로 실리므로 노드 ID(rule_career_03)는 읽을 수 없다.
        return sorted({
            self.label(e.from_)
            for e in self.in_edges.get(event_id, [])
            if e.type == "triggers" and self._rule_polarity(e.from_, key) == opposite
        })

    def _signal_paths(self, event_id: str, max_hops: int) -> list[EvidencePath]:
        """이벤트에서 역방향 DFS로 신호 노드까지의 경로를 수집(신호→이벤트로 뒤집어 반환)."""
        paths: list[EvidencePath] = []

        def walk(node_id: str, trail: list[str], weight: float, depth: int) -> None:
            incoming = [
                e for e in self.in_edges.get(node_id, [])
                if e.type in _UPSTREAM_EDGE_TYPES and e.from_ not in trail
            ]
            if depth >= max_hops or not incoming:
                if len(trail) > 1:  # 이벤트 단독 경로는 제외
                    paths.append(EvidencePath(
                        nodes=list(reversed(trail)),
                        readable=[self.label(n) for n in reversed(trail)],
                        weight_sum=round(weight, 4),
                    ))
                return
            for e in incoming:
                walk(e.from_, [*trail, e.from_], weight + (e.weight or 0.0), depth + 1)

        walk(event_id, [event_id], 0.0, 0)
        # 가중 합 큰 경로 우선.
        return sorted(paths, key=lambda p: -p.weight_sum)


# ── 명식 층: 구조 사실 만들기·렌더 ───────────────────────────────────────────


def timeline_year_of(period: str) -> int | None:
    """후보 기간 라벨('YYYY-MM'·'YYYY')이 속한 타임라인 연도 — 절기월 1월은 앞 해에 속한다."""
    if not period[:4].isdigit():
        return None
    year = int(period[:4])
    return year - 1 if period[5:7] == "01" else year


def structure_facts(
    natal: Sequence[DetectedPattern], timelines: Sequence[PatternTimeline],
) -> dict[str, StructureFact]:
    """엔진 판정(원국 감지 + 구조 타임라인)을 그래프 검색 입력으로 옮긴다(재판정 없음).

    Args:
        natal: `detect_structure_patterns` 결과(원국에서 성립한 구조 전부).
        timelines: 후보 기간이 걸친 해의 `PatternTimeline`(시주 미상 타임라인은 건너뛴다).

    Returns:
        pattern_id → StructureFact. 원국 성립 구조는 모두 들어가고, 원국 미성립 구조는 타임라인의
        어느 층에서든 달라진(신규 성립·충족 등) 것만 들어간다. '변동 없음' 층은 싣지 않는다.
    """
    facts: dict[str, StructureFact] = {
        p.pattern_id: StructureFact(
            pattern_id=p.pattern_id, name_ko=p.name_ko, natal=True, strength=p.strength,
        )
        for p in natal
    }
    seen: set[tuple[str, str]] = set()
    for tl in timelines:
        if tl.hour_unknown:
            continue
        for row in tl.rows:
            cells: list[tuple[str, str, str, PatternTimelineCell | None]] = [
                ("daewoon", "", f"대운 {tl.daewoon_ganji}", row.daewoon),
                ("year", "", f"세운 {tl.year_ganji} {tl.year}년", row.year),
            ]
            for i, cell in enumerate(row.months):
                if i < len(tl.month_labels):
                    ganji = tl.month_ganji[i] if i < len(tl.month_ganji) else ""
                    label = tl.month_labels[i]
                    cells.append(("month", label, f"월운 {label} {ganji}".rstrip(), cell))
            for scope, month, head, cell in cells:
                if cell is None or cell.status == "unchanged":
                    continue
                if scope == "daewoon" and not tl.daewoon_ganji:
                    continue
                if scope == "year" and not tl.year_ganji:
                    continue
                text = f"{head} {cell.label}" + (f"({cell.legs})" if cell.legs else "")
                # 같은 대운은 여러 해 타임라인에 되풀이된다 — 구조·문구가 같으면 한 번만 싣되,
                # 해마다 기간 필터에 걸리도록 층은 해별로 남긴다.
                if (row.pattern_id, f"{scope}:{tl.year}:{month}") in seen:
                    continue
                seen.add((row.pattern_id, f"{scope}:{tl.year}:{month}"))
                fact = facts.get(row.pattern_id)
                if fact is None:
                    fact = facts[row.pattern_id] = StructureFact(
                        pattern_id=row.pattern_id, name_ko=row.name_ko,
                        natal=row.natal_established,
                    )
                fact.layers.append(
                    StructureLayer(scope=scope, year=tl.year, month=month, text=text)
                )
    return facts


def render_structure_links(
    links: Iterable[StructureLink], periods: Iterable[str],
) -> list[str]:
    """'이어진 구조' 문구 — 이 사건의 후보 기간에 걸친 층만 남겨 구조당 한 구절로 만든다.

    Args:
        links: `EvidenceBundle.structure_links`.
        periods: 이 사건으로 고른 후보의 기간 라벨('YYYY-MM'·'YYYY'). 대운·세운 층은 그 기간이
            속한 해의 것만, 월운 층은 그 달의 것만 남긴다 — 고르지 않은 달의 변동을 끌어오지 않는다.

    Returns:
        '관다신약(원국 성립 · 세운 丙午 2026년 강화 · 월운 2026-11 己亥 강화)' 꼴 문구 목록
        (최대 `MAX_STRUCTURE_LINKS`). 원국 미성립인데 이 기간에 걸린 층도 없는 구조는 뺀다.
    """
    wanted = [p for p in dict.fromkeys(periods) if p]
    years = {y for p in wanted if (y := timeline_year_of(p)) is not None}
    months = {p for p in wanted if len(p) == 7}
    out: list[tuple[int, str]] = []
    for link in links:
        kept: list[StructureLayer] = []
        seen_text: set[str] = set()
        ordered = sorted(
            link.layers, key=lambda la: (_SCOPE_ORDER.get(la.scope, 9), la.year, la.month),
        )
        for layer in ordered:
            hit = layer.month in months if layer.scope == "month" else layer.year in years
            if hit and layer.text not in seen_text:
                seen_text.add(layer.text)
                kept.append(layer)
        if not link.natal and not kept:
            continue
        head = "원국 성립" if link.natal else "원국 미성립"
        parts = [head, *(la.text for la in kept[:MAX_LINK_LAYERS])]
        out.append((0 if kept else 1, f"{link.name_ko}({' · '.join(parts)})"))
    # 이 기간에 달라지는 구조를 앞에(안정 정렬 — 입력 순서가 곧 성립 강도 순).
    return [text for _, text in sorted(out, key=lambda t: t[0])][:MAX_STRUCTURE_LINKS]
