"""글자 물상 층 — 일간 × 상대 글자의 그림 이름 100칸(십간론, 2026-12-29, 서술 전용).

배경(doc/v2_2/STRUCTURE_TERMS_AUDIT_2026-12-29.md): 기토탁임(己土濁壬)·독산고목(禿山孤木)처럼 일간이
다른 글자를 만나 이루는 그림의 이름은 구조 패턴 사전에 6종만 있었고 나머지는 엔진 근거 없이 답이
나갔다. 데굴님 결정(2026-12-29 "천간 글자 쌍 물상부터 진행해, 지지 본기까지 봐야해"):

- **판정**: 일간 기준으로 연·월·시 천간과 지지의 본기에 있는 글자마다 한 칸. 같은 글자가 여러
  자리에 있으면 한 칸에 자리를 모은다. 방향이 있다(己 일간 × 壬 ≠ 壬 일간 × 己).
- **드러남·숨음(2026-12-29 교정)**: 천간 자리가 하나라도 있는 칸은 '천간에 드러남', 지지 본기로만
  선 칸은 '지지에 숨음'으로 갈라 적는다(窮通寶鑑의 透干 상격·藏支 하격). 드러난 칸을 먼저 싣는다.
- **창고 지지 제외(같은 교정)**: 辰·戌·丑·未의 본기는 칸을 만들지 않는다. 네 글자는 다른 오행을
  품은 창고의 흙이라 戊·己 천간과 같은 그림으로 읽을 수 없다(제방 층이 戊·戌 = 둑, 辰·丑 = 물을 품어
  제방이 어렵다로 가르는 것과 같은 까닭).
- **시주 미상**: 아는 세 기둥의 글자만 본다(블록 끝에 그 사실을 한 줄로 밝힌다).
- **겹치는 칸**: 같은 두 글자를 이미 판정하는 구조 패턴(乙×甲 등라계갑·丁×丙 병화탈광·
  丁×庚 정화련금)이 원국에서 성립하면 이 층에서는 다시 싣지 않는다.
- 이름과 그림은 두 글자가 만난 모양일 뿐 길흉 판정이 아니다. 점수·용신·사건 선발에 관여하지 않는다.

무작위 1,000명식 기준 한 명식에 평균 4.34칸(드러난 칸 2.60칸)이라 주제 질문에는 그 주제 십성의
칸만 싣고, 성향 질문과 글자 물상을 물은 질문에만 전체를 싣는다.

순수 함수다. 채팅 말미 블록, 리포트 성향 섹션, 만세력 화면(`stem_pair_display`)이 같은 판정을 쓴다.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING

from saju_shared_types.constants import main_hidden_stem, ten_god
from saju_shared_types.enums import Branch, Stem
from saju_shared_types.manse_result import ManseV2Result
from saju_shared_types.stem_pair_image import StemPairImage, StemPairSpot
from saju_shared_types.structure_patterns import PatternTimelineCell, StemPairTimelineRow

from .ten_god_element import GROUP_NAMES, topic_groups

if TYPE_CHECKING:
    from .pattern_transit import GlyphAction, LuckGlyph

_DICT_PATH = (
    Path(__file__).resolve().parents[3]
    / "dictionaries" / "interpretations" / "stem_pair_image.json"
)

_STEM_POS: tuple[str, ...] = ("year", "month", "hour")
_BRANCH_POS: tuple[str, ...] = ("year", "month", "day", "hour")
_POS_KO: dict[str, str] = {"year": "연", "month": "월", "day": "일", "hour": "시"}
#: 본기로 칸을 만들지 않는 지지 — 다른 오행을 품은 창고의 흙(원국·운 공통).
_STORAGE_BRANCHES: frozenset[str] = frozenset({"辰", "戌", "丑", "未"})
_GOD_GROUP: dict[str, str] = {
    "비견": "비겁", "겁재": "비겁", "식신": "식상", "상관": "식상",
    "편재": "재성", "정재": "재성", "편관": "관성", "정관": "관성",
    "편인": "인성", "정인": "인성",
}
#: 성별 → 배우자성 십성군(관계 영역의 주제 군).
_PARTNER_GROUP: dict[str, str] = {"male": "재성", "female": "관성"}
#: 구조 패턴 이름으로 먼저 쓰이는 이름 — 이 이름만으로는 글자 물상을 물은 질문으로 보지 않는다
#: (토다금매 = 오행 과다 패턴, 등라계갑 = 천간 배합 패턴).
_ASK_EXCLUDED_NAMES: frozenset[str] = frozenset({"토다금매", "등라계갑"})
#: 이름을 대지 않고 글자 물상 전체를 물은 질문.
_GENERIC_RE = re.compile(r"물상|십간론|十干論")


@dataclass(frozen=True)
class StemPairAsk:
    """글자 물상을 물은 질문의 대상.

    Attributes:
        names: 물은 이름(사전 순서). 비어 있으면 이름 없이 전체를 물은 질문이다.
    """

    names: tuple[str, ...]


@dataclass(frozen=True)
class StemPairFact:
    """원국에서 선 글자 물상 한 칸.

    Attributes:
        name: 이름(한글).
        hanja: 한자 이름.
        day_stem: 일간.
        other: 상대 글자.
        ten_god: 상대 글자의 십성(일간 기준).
        group: 그 십성의 십성군.
        spots: (기둥, 'stem'|'main', 지지) — 천간이면 지지는 빈 문자열.
        text: 그림 뜻.
        note: 덧붙이는 한 줄(없으면 None).
        tier_label: 드러남·숨음 표기(사전 `tierLabel`) — 줄에 그대로 싣는다.
    """

    name: str
    hanja: str
    day_stem: str
    other: str
    ten_god: str
    group: str
    spots: tuple[tuple[str, str, str], ...]
    text: str
    note: str | None = None
    tier_label: str = ""

    @property
    def exposed(self) -> bool:
        """천간에 드러난 칸인가 — 천간 자리가 하나라도 있으면 참(지지 본기로만 서면 거짓)."""
        return any(kind == "stem" for _pos, kind, _b in self.spots)

    @property
    def place(self) -> str:
        """자리 표기 — "연간 庚" · "월지 亥·일지 亥의 본기 壬" 꼴(천간 → 지지 본기)."""
        stems = [f"{_POS_KO[pos]}간" for pos, kind, _b in self.spots if kind == "stem"]
        mains = [f"{_POS_KO[pos]}지 {b}" for pos, kind, b in self.spots if kind == "main"]
        parts: list[str] = []
        if stems:
            parts.append("·".join(stems) + f" {self.other}")
        if mains:
            parts.append("·".join(mains) + f"의 본기 {self.other}")
        return " · ".join(parts)

    @property
    def spot(self) -> str:
        """자리 + 십성 — "월지 亥·일지 亥의 본기 壬(정재)" 꼴."""
        return f"{self.place}({self.ten_god})"

    @property
    def line(self) -> str:
        """프롬프트 한 줄."""
        tail = f" {self.note}" if self.note else ""
        tier = f" · {self.tier_label}" if self.tier_label else ""
        return f"- {self.name}({self.hanja}) — {self.spot}{tier}: {self.text}{tail}"


@lru_cache(maxsize=1)
def _dictionary() -> dict:
    """글자 물상 사전(프로세스 캐시)."""
    data: dict = json.loads(_DICT_PATH.read_text(encoding="utf-8"))
    return data


@lru_cache(maxsize=1)
def _cells() -> dict[tuple[str, str], dict]:
    """(일간, 상대 글자) → 사전 칸."""
    return {(str(it["dayStem"]), str(it["other"])): it for it in _dictionary()["items"]}


def cell(day_stem: str, other: str) -> dict | None:
    """(일간, 상대 글자)의 사전 칸 — 없으면 None."""
    return _cells().get((day_stem, other))


# ── 질문 표지 ────────────────────────────────────────────────────────────────────
def stem_pair_ask(question: str) -> StemPairAsk | None:
    """질문이 글자 물상을 물었는지 문자열 표지로 판정한다(아니면 None).

    질문 분류 결과에 기대지 않는다. 이름(한글·한자)이 질문에 들어 있으면 그 이름을, '물상'·'십간론'
    이라고만 물었으면 전체를 물은 것으로 본다. 구조 패턴 이름으로 먼저 쓰이는 이름(토다금매·
    등라계갑)만 있는 질문은 받지 않는다 — 그 질문은 구조 패턴 층이 답한다.

    Args:
        question: 사용자 질문.

    Returns:
        물은 대상. 표지가 없으면 None.
    """
    names: list[str] = []
    for it in _dictionary()["items"]:
        name = str(it["name"])
        if name in names or name in _ASK_EXCLUDED_NAMES:
            continue
        if name in question or str(it["hanja"]) in question:
            names.append(name)
    if names:
        return StemPairAsk(names=tuple(names))
    if _GENERIC_RE.search(question):
        return StemPairAsk(names=())
    return None


def is_stem_pair_question(question: str) -> bool:
    """글자 물상을 물은 질문인가(`stem_pair_ask` 의 참·거짓)."""
    return stem_pair_ask(question) is not None


# ── 판정 ────────────────────────────────────────────────────────────────────────
def _covered_pattern_ids(result: ManseV2Result) -> set[str]:
    """원국에서 성립한 구조 패턴 id — 겹치는 칸을 빼는 데 쓴다."""
    from .structure_patterns import detect_structure_patterns

    return {d.pattern_id for d in detect_structure_patterns(result)}


def stem_pair_facts(result: ManseV2Result, *, include_covered: bool = False) -> list[StemPairFact]:
    """원국의 글자 물상 목록 — 천간에 드러난 칸 → 지지에 숨은 칸, 그 안에서는 자리 순.

    상대 글자는 연·월·시 천간과 지지의 본기에서 찾는다. 창고 지지(辰·戌·丑·未)의 본기는 칸을 만들지
    않는다(`_STORAGE_BRANCHES`).

    Args:
        result: 대상 명식.
        include_covered: 참이면 구조 패턴이 이미 판정한 칸도 싣는다(운 대조·테스트용).

    Returns:
        칸 목록. 기둥이 없으면 빈 목록. 시주 미상이면 아는 세 기둥의 글자만 본다.
    """
    pillars = result.pillars
    if pillars is None:
        return []
    dm = str(pillars.day.stem)
    found: dict[str, list[tuple[str, str, str]]] = {}
    for pos in _STEM_POS:
        pil = getattr(pillars, pos)
        if pil is not None:
            found.setdefault(str(pil.stem), []).append((pos, "stem", ""))
    for pos in _BRANCH_POS:
        pil = getattr(pillars, pos)
        if pil is not None and str(pil.branch) not in _STORAGE_BRANCHES:
            main = str(main_hidden_stem(Branch(pil.branch)))
            found.setdefault(main, []).append((pos, "main", str(pil.branch)))
    tiers: dict[str, str] = dict(_dictionary()["tierLabel"])
    covered: set[str] | None = None
    out: list[StemPairFact] = []
    for other, spots in found.items():
        item = cell(dm, other)
        if item is None:  # 사전은 100칸 전부를 채운다 — 방어용
            continue
        cover_id = item.get("coveredBy")
        if cover_id and not include_covered:
            if covered is None:
                covered = _covered_pattern_ids(result)
            if cover_id in covered:
                continue
        god = str(ten_god(Stem(dm), Stem(other)))
        exposed = any(kind == "stem" for _pos, kind, _b in spots)
        out.append(StemPairFact(
            name=str(item["name"]), hanja=str(item["hanja"]), day_stem=dm, other=other,
            ten_god=god, group=_GOD_GROUP.get(god, ""), spots=tuple(spots),
            text=str(item["text"]), note=item.get("note"),
            tier_label=tiers["exposed" if exposed else "hidden"],
        ))
    out.sort(key=lambda f: not f.exposed)  # 안정 정렬 — 드러난 칸을 먼저, 그 안은 자리 순
    return out


def _partner_group(result: ManseV2Result) -> str | None:
    gender = str((result.input_summary or {}).get("gender") or "")
    return _PARTNER_GROUP.get(gender)


def _pattern_name(pattern_id: str) -> str:
    """구조 패턴 id → 한글 이름(사전에 없으면 id 그대로)."""
    from .structure_patterns import load_structure_patterns

    for entry in load_structure_patterns().patterns:
        if entry.pattern_id == pattern_id:
            return str(entry.name_ko)
    return pattern_id


def stem_pair_block(
    result: ManseV2Result,
    domain: str | None,
    *,
    event_key: str | None = None,
    groups: Sequence[str] | None = None,
    all_groups: bool = False,
    ask: StemPairAsk | None = None,
) -> list[str]:
    """글자 물상 블록(채팅 말미·리포트 성향 섹션 공용) — 실을 줄이 없으면 빈 목록.

    대상 칸: 물은 질문·성향 질문(`all_groups`)이면 전체, `groups` 를 주면 그 십성군의 칸, 관계
    영역이면 성별의 배우자성 군, 그 밖에는 십성 자리 층과 같은 주제 표
    (`ten_god_element.topic_groups` — 재물 = 재성, 직업 = 관성·식상, 사업 = 재성·식상, 학업 = 인성).

    Args:
        result: 대상 명식.
        domain: 질문·섹션 도메인 값.
        event_key: 의도 사건 키(사업 사건이면 재성·식상).
        groups: 주제 십성군을 직접 정한다(총운 F-06c). 모르는 이름이 섞이면 빈 목록.
        all_groups: 참이면 전체 칸(성향 질문).
        ask: 글자 물상을 물은 질문의 대상(`stem_pair_ask`). 주면 전체 칸과 답의 틀을 싣고, 물은
            이름이 이 명식에 없으면 낱말 뜻 줄을 싣는다(없다는 사실이 답이다).

    Returns:
        머리말 + 칸별 줄 (+ 낱말 뜻·구조 패턴 안내 줄) + (시주 미상 줄) + 사용 규칙 (+ 답의 틀).
    """
    data = _dictionary()
    pillars = result.pillars
    if pillars is None:
        return []
    facts = stem_pair_facts(result)
    if ask is None and not all_groups:
        topics: tuple[str, ...] | None
        if groups is not None:
            topics = tuple(groups) if all(g in GROUP_NAMES for g in groups) else None
        elif domain == "relationship":
            spouse = _partner_group(result)
            topics = (spouse,) if spouse is not None else None
        else:
            topics = topic_groups(domain, event_key)
        if not topics:
            return []
        facts = [f for f in facts if f.group in topics]
        if not facts:
            return []
    lines: list[str] = [str(data["header"])]
    lines += [f.line for f in facts]
    if ask is not None and ask.names:
        dm = str(pillars.day.stem)
        held = {f.name for f in facts}
        for name in ask.names:
            if name in held:
                continue
            cands = [it for it in data["items"] if it["name"] == name]
            own = next((it for it in cands if it["dayStem"] == dm), None)
            cover_id = own.get("coveredBy") if own is not None else None
            if own is not None and cover_id and any(
                f.name == name for f in stem_pair_facts(result, include_covered=True)
            ):
                # 이 명식에 있지만 구조 패턴 층이 이미 판정한 칸 — 그 줄로 서술하게 안내한다.
                lines.append(str(data["coveredLine"]).format(
                    name=name, hanja=own["hanja"], pattern=_pattern_name(str(cover_id)),
                ))
                continue
            for it in cands:
                lines.append(str(data["termMeaning"]).format(
                    name=name, hanja=it["hanja"], dayStem=it["dayStem"], other=it["other"],
                    text=it["text"],
                ))
    if pillars.hour is None:
        lines.append(str(data["hourUnknown"]))
    lines.append(str(data["rule"]))
    if ask is not None:
        lines.append(str(data["askedFrame"]))
    return lines


def stem_pair_display(result: ManseV2Result) -> list[StemPairImage]:
    """만세력 화면용 글자 물상 목록 — 블록과 같은 판정·같은 문구.

    Args:
        result: 대상 명식.

    Returns:
        칸마다 1건(드러난 칸 → 숨은 칸). 기둥이 없으면 빈 목록. 시주 미상이면 아는 세 기둥의
        글자만.
    """
    return [
        StemPairImage(
            name=f.name, hanja=f.hanja, day_stem=f.day_stem, other=f.other, ten_god=f.ten_god,
            spots=[
                StemPairSpot(pillar=pos, kind=kind, branch=branch or None)
                for pos, kind, branch in f.spots
            ],
            text=f.text, note=f.note, exposed=f.exposed, tier_label=f.tier_label,
        )
        for f in stem_pair_facts(result)
    ]


# ── 운 적용 ──────────────────────────────────────────────────────────────────────
# 데굴님 질문(2026-12-29 "운에 의해서 강화되고 해소되는 것도 반영되는거지?")과 운 풀이 위계 의견
# (대운 = 10년 동안 원국 글자처럼 함께 서는 판, 세운·월운 = 그 판 위에서 스치며 건드리는 글자)에
# 따라 층별로 따로 본다. 판정 규칙은 운 적용 구조 상태(doc/v2_2/PATTERN_TRANSIT_STATES.md)의 천간
# 배합(T5)과 같다 — 층 누적(원국+대운 → +세운 → +월운), 각 층은 직전 층 대비, 변화는 원국 칸 바탕,
# 월운 층은 '멈춤'을 쓰지 않는다(최대 '약해짐'), 시주 미상은 계산하지 않는다. 합·충은 다시 판정하지
# 않고 `pattern_transit.glyph_actions` 의 결과(합거 0·묶임 0.5·충 0.7·合化)를 읽는다.
# 위 층 운 천간으로 든 칸(예: 대운 천간 壬)도 아래 층 글자에 묶이면 같은 규칙으로 약해짐·멈춤을
# 낸다 — 대운에서 든 그림이 어느 달의 합으로 묶였는데 표지 없이 사라져 보이지 않게 한다.
#
# 교정(2026-12-29 데굴님 지적 — 庚申 丁亥 己亥 己巳 명식의 壬辰 대운에 "경연상배 듦(지지 辰의 본기
# 戊)"이 나감): 운에서 칸을 세우는 글자는 **운 천간뿐**이다. 일간과 그림을 이루는 것은 천간에 선
# 글자이고, 운 지지는 원국 지지와 합·충으로 작용하는 자리라 그 본기를 일간의 짝으로 세지 않는다
# (그 대운의 辰은 壬 아래에서 申과 水 쪽으로 묶이는 글자였다). 원국 지지의 본기는 원국 칸의 무게로만
# 세고, 창고 지지는 원국에서도 세지 않는다.
_LAYER_KO: dict[str, str] = {"daewoon": "대운", "year": "세운", "month": "월운", "day": "일운"}
_LUCK_ORDER: tuple[str, ...] = ("new", "strengthened", "resolved", "weakened")
_STEM_ORDER: tuple[str, ...] = tuple(str(s) for s in Stem)
_EPS = 1e-6


@dataclass(frozen=True)
class StemPairLuckState:
    """운 한 층에서 글자 물상 한 칸의 상태(직전 층 대비).

    Attributes:
        other: 상대 글자.
        name: 이름. hanja: 한자 이름. ten_god: 상대 글자의 십성. group: 십성군.
        status: new(원국에 없던 칸이 듦) | strengthened(있는 칸에 같은 글자가 겹쳐 듦) |
            weakened(원국 글자·위 층에서 든 글자가 합·충으로 묶이거나 흔들림) |
            resolved(합거·合化로 멈춤) |
            unchanged.
        operating: 이 층에서 그 칸이 서 있는가.
        natal: 원국에 있는 칸인가.
        evidence: 근거 글자 — 든 칸은 "천간 壬", 약해진 칸은 원국 자리나 위 층 운 글자 자리
            ("대운 천간 壬").
        text: 그림 뜻.
    """

    other: str
    name: str
    hanja: str
    ten_god: str
    group: str
    status: str
    operating: bool
    natal: bool
    evidence: str
    text: str


def _weights(actions: Sequence[GlyphAction]) -> dict[str, float]:
    """글자별 작용 무게 — 천간은 그 글자, 원국 지지는 본기 글자로 센다(합거·合化 = 0).

    운 지지와 창고 지지는 세지 않는다(`_action_other` 가 None).
    """
    out: dict[str, float] = {}
    for a in actions:
        other = _action_other(a)
        if other is None:
            continue
        out[other] = out.get(other, 0.0) + _action_weight(a)
    return out


def _action_other(a: GlyphAction) -> str | None:
    """작용 글자가 가리키는 상대 글자 — 천간은 그 글자, 원국 지지는 본기.

    운 지지(`layer_index >= 0`)와 창고 지지(辰·戌·丑·未)는 칸을 만들지 않으므로 None.
    """
    if a.kind == "stem":
        return str(a.char)
    if a.layer_index >= 0 or a.char in _STORAGE_BRANCHES:
        return None
    return str(main_hidden_stem(Branch(a.char)))


def _action_weight(a: GlyphAction) -> float:
    return 0.0 if a.transformed else float(a.factor)


def _reduced_places(
    other: str,
    fact: StemPairFact | None,
    prev_actions: Sequence[GlyphAction],
    now_actions: Sequence[GlyphAction],
) -> str:
    """이 층에서 무게가 줄어든 글자의 자리 — 원국 글자는 원국 자리, 위 층 운 글자는 "대운 천간 壬".

    Args:
        other: 상대 글자.
        fact: 원국 칸(없으면 None).
        prev_actions: 직전 층까지의 글자 작용.
        now_actions: 이 층까지의 글자 작용.

    Returns:
        자리 표기(' · ' 로 이음). 줄어든 글자를 찾지 못하면 원국 자리(없으면 빈 문자열).
    """
    before = {(a.layer_index, a.position, a.kind): _action_weight(a) for a in prev_actions}
    natal_hit = False
    luck: list[str] = []
    for a in now_actions:
        if _action_other(a) != other:
            continue
        was = before.get((a.layer_index, a.position, a.kind))
        if was is None or _action_weight(a) >= was - _EPS:
            continue
        if a.layer_index < 0:
            natal_hit = True
        else:
            layer_ko = _LAYER_KO.get(str(a.layer), str(a.layer))
            luck.append(f"{layer_ko} 천간 {a.char}")
    parts = ([fact.place] if (natal_hit and fact is not None) else []) + luck
    if not parts and fact is not None:
        return fact.place
    return " · ".join(parts)


def stem_pair_luck_states(
    result: ManseV2Result, stack: Sequence[LuckGlyph], *, include_unchanged: bool = False,
) -> list[StemPairLuckState]:
    """운 스택 마지막 층에서 달라지는 글자 물상 칸 — 직전 층(없으면 원국) 대비.

    Args:
        result: 대상 명식(시주 있음).
        stack: `pattern_transit.LuckGlyph` 목록(대운 → 세운 → 월운 순 누적). 마지막 층을 판정한다.
            칸을 세우거나 보태는 것은 그 층의 운 천간뿐이다.
        include_unchanged: 참이면 변동 없는 칸(원국 칸·위 층에서 든 칸)도 싣는다(화면 흐름표용).

    Returns:
        상태 목록(듦 → 겹쳐 듦 → 멈춤 → 약해짐 → 변동 없음 순, 같은 상태 안에서는 글자 순).
        기둥이 없거나 시주 미상·스택이 비면 빈 목록. 구조 패턴이 이미 판정하는 칸은 뺀다.
    """
    from .pattern_transit import glyph_actions

    pillars = result.pillars
    if pillars is None or pillars.hour is None or not stack:
        return []
    dm = str(pillars.day.stem)
    natal_facts = {f.other: f for f in stem_pair_facts(result, include_covered=True)}
    covered = _covered_pattern_ids(result)
    prev_actions = glyph_actions(result, list(stack[:-1]))
    prev = _weights(prev_actions)
    now_actions = glyph_actions(result, list(stack))
    now = _weights(now_actions)
    last = len(stack) - 1
    layer = str(stack[-1].layer)
    brought: dict[str, list[str]] = {}
    for a in now_actions:
        # 운에서 칸을 세우는 글자는 운 천간뿐이다(운 지지의 본기는 세지 않는다).
        if a.layer_index != last or a.kind != "stem" or a.transformed or a.factor <= 0:
            continue
        where = f"천간 {a.char}"
        if a.factor < 1.0:
            where += "(합으로 묶임)"
        brought.setdefault(str(a.char), []).append(where)
    out: list[StemPairLuckState] = []
    for other in sorted(set(prev) | set(now) | set(brought), key=lambda s: _STEM_ORDER.index(s)):
        item = cell(dm, other)
        if item is None or (item.get("coveredBy") and item["coveredBy"] in covered):
            continue
        fact = natal_facts.get(other)
        p, n = prev.get(other, 0.0), now.get(other, 0.0)
        if other in brought:
            status = "strengthened" if (fact is not None or p > _EPS) else "new"
            evidence = " · ".join(brought[other])
        elif p > _EPS and n <= _EPS:
            status = "weakened" if layer == "month" else "resolved"
            evidence = _reduced_places(other, fact, prev_actions, now_actions)
        elif n < p - _EPS:
            status = "weakened"
            evidence = _reduced_places(other, fact, prev_actions, now_actions)
        else:
            status = "unchanged"
            evidence = ""
        if status == "unchanged" and not include_unchanged:
            continue
        god = str(ten_god(Stem(dm), Stem(other)))
        out.append(StemPairLuckState(
            other=other, name=str(item["name"]), hanja=str(item["hanja"]), ten_god=god,
            group=_GOD_GROUP.get(god, ""), status=status, operating=n > _EPS,
            natal=fact is not None, evidence=evidence, text=str(item["text"]),
        ))
    order = {s: i for i, s in enumerate((*_LUCK_ORDER, "unchanged"))}
    out.sort(key=lambda s: order[s.status])
    return out


def stem_pair_timeline_rows(
    result: ManseV2Result,
    *,
    daewoon_ganji: str | None,
    year_ganji: str | None,
    months: Sequence[tuple[str, str, str]],
) -> list[StemPairTimelineRow]:
    """선택 연도의 글자 물상 흐름 — 칸마다 원국·대운·세운·12달 상태(만세력 화면용).

    구조 배합 흐름(`pattern_transit.build_pattern_timeline`)과 같은 층 누적·같은 비교 기준(대운 =
    원국 대비, 세운 = 대운 대비, 월 = 세운 대비)이다. 원국 칸과, 어느 층에서든 상태가 달라진 칸만
    행으로 싣는다.

    Args:
        result: 대상 명식.
        daewoon_ganji: 그 해의 대운 간지(없으면 None).
        year_ganji: 그 해의 세운 간지.
        months: (label 'YYYY-MM', 천간, 지지) 목록(절기월 순).

    Returns:
        행 목록(원국 칸 → 운에서만 드는 칸, 글자 순). 시주 미상이면 빈 목록.
    """
    from .pattern_transit import LuckGlyph

    pillars = result.pillars
    if pillars is None or pillars.hour is None:
        return []
    labels: dict[str, str] = dict(_dictionary()["luckStatus"])

    def _cells(stack: list[LuckGlyph]) -> dict[str, StemPairLuckState]:
        return {s.other: s for s in stem_pair_luck_states(result, stack, include_unchanged=True)}

    base: list[LuckGlyph] = []
    dw_cells: dict[str, StemPairLuckState] = {}
    if daewoon_ganji and len(daewoon_ganji) == 2:
        base.append(LuckGlyph("daewoon", daewoon_ganji[0], daewoon_ganji[1]))
        dw_cells = _cells(base)
    yr_cells: dict[str, StemPairLuckState] = {}
    if year_ganji and len(year_ganji) == 2:
        base.append(LuckGlyph("year", year_ganji[0], year_ganji[1]))
        yr_cells = _cells(base)
    month_cells = [
        _cells([*base, LuckGlyph("month", stem, branch)]) for _lb, stem, branch in months
    ]
    natal = {f.other: f for f in stem_pair_facts(result)}
    layers = [dw_cells, yr_cells, *month_cells]
    others = set(natal)
    for layer in layers:
        others |= {o for o, s in layer.items() if s.status != "unchanged"}

    def _cell(state: StemPairLuckState | None) -> PatternTimelineCell | None:
        if state is None:
            return None
        return PatternTimelineCell(
            status=state.status,
            operating=state.operating, label=labels[state.status], legs=state.evidence,
        )

    dm = str(pillars.day.stem)
    rows: list[StemPairTimelineRow] = []
    for other in sorted(others, key=lambda o: (o not in natal, _STEM_ORDER.index(o))):
        item = cell(dm, other)
        if item is None:
            continue
        rows.append(StemPairTimelineRow(
            other=other, name_ko=str(item["name"]), name_hanja=str(item["hanja"]),
            natal_established=other in natal,
            daewoon=_cell(dw_cells.get(other)), year=_cell(yr_cells.get(other)),
            months=[_cell(mc.get(other)) for mc in month_cells], text=str(item["text"]),
        ))
    return rows


def _state_text(states: Sequence[StemPairLuckState], labels: dict[str, str]) -> str:
    return " · ".join(
        f"{s.name} {labels[s.status]}" + (f"({s.evidence})" if s.evidence else "") for s in states
    )


def stem_pair_luck_lines(
    result: ManseV2Result,
    *,
    daewoon_by_year: Mapping[int, str],
    sewoon_by_year: Mapping[int, str],
    month_ganji: Mapping[str, str],
    labels: Sequence[str],
    groups: Sequence[str] | None = None,
    max_years: int | None = None,
    max_months: int | None = None,
) -> list[str]:
    """질문·섹션 기간의 운에서 드는 글자 물상과 원국 칸의 변화 — 층별 한 줄씩.

    '원국 구조 × 운에서 온 글자' 블록(`luck_structure_tags.natal_luck_role_lines`)과 같은 입력·같은
    라벨 규칙을 쓴다: 기간 라벨('YYYY'·'YYYY-MM')의 관할 대운(중복 제거) → 세운 → 월운. 세운·월운은
    상한을 넘으면 그 층을 통째로 뺀다(여러 해·여러 달 기간은 대운 판만 깐다).

    Args:
        result: 대상 명식.
        daewoon_by_year: 연도 → 관할 대운 간지(`pattern_transit.daewoon_ganji_by_year`).
        sewoon_by_year: 연도 → 세운 간지.
        month_ganji: 절기월 라벨 → 월운 간지(월 줄을 실을 라벨만 있으면 된다).
        labels: 기간 라벨.
        groups: 십성군을 주면 그 군의 칸만 싣는다(주제 질문). None 이면 전체.
        max_years: 세운 줄 상한(None = `ROLE_BLOCK_MAX_YEARS`). 0 이면 세운 줄을 싣지 않는다.
        max_months: 월운 줄 상한(None = `ROLE_BLOCK_MAX_MONTHS`).

    Returns:
        머리말 + 층별 줄 + 이름 뜻 줄 + 사용 규칙. 시주 미상이거나 실을 줄이 없으면 빈 목록.
    """
    from .luck_structure_tags import ROLE_BLOCK_MAX_MONTHS, ROLE_BLOCK_MAX_YEARS
    from .pattern_transit import LuckGlyph

    pillars = result.pillars
    if pillars is None or pillars.hour is None:
        return []
    data = _dictionary()
    status_ko: dict[str, str] = dict(data["luckStatus"])
    year_cap = ROLE_BLOCK_MAX_YEARS if max_years is None else max_years
    month_cap = ROLE_BLOCK_MAX_MONTHS if max_months is None else max_months
    asked_months = {lb for lb in labels if len(lb) == 7}
    month_labels = (
        sorted(lb for lb in asked_months if lb in month_ganji)
        if len(asked_months) <= month_cap else []
    )
    # 절기월 1월은 앞 해의 세운에 속한다.
    month_year = {lb: int(lb[:4]) - (1 if lb[5:7] == "01" else 0) for lb in asked_months}
    years = sorted(
        {int(lb) for lb in labels if len(lb) == 4 and lb.isdigit()} | set(month_year.values())
    )
    if not years:
        return []
    named: dict[str, StemPairLuckState] = {}

    def _pick(stack: list[LuckGlyph]) -> list[StemPairLuckState]:
        states = stem_pair_luck_states(result, stack)
        if groups is not None:
            states = [s for s in states if s.group in groups]
        for s in states:
            named.setdefault(s.name, s)
        return states

    def _base(y: int) -> list[LuckGlyph]:
        dw = daewoon_by_year.get(y)
        return [LuckGlyph("daewoon", dw[0], dw[1])] if dw and len(dw) == 2 else []

    body: list[str] = []
    seen_dw: list[str] = []
    for y in years:
        dw = daewoon_by_year.get(y)
        if not dw or len(dw) != 2 or dw in seen_dw:
            continue
        seen_dw.append(dw)
        states = _pick(_base(y))
        if states:
            body.append(f"대운 {dw}(원국 대비): {_state_text(states, status_ko)}")
    if len(years) <= year_cap:
        for y in years:
            sw = sewoon_by_year.get(y)
            if not sw or len(sw) != 2:
                continue
            states = _pick([*_base(y), LuckGlyph("year", sw[0], sw[1])])
            if states:
                body.append(f"세운 {sw} {y}년(대운 대비): {_state_text(states, status_ko)}")
    for lb in month_labels:
        y, mg = month_year[lb], month_ganji[lb]
        if len(mg) != 2:
            continue
        sw = sewoon_by_year.get(y)
        stack = [
            *_base(y), *([LuckGlyph("year", sw[0], sw[1])] if sw and len(sw) == 2 else []),
            LuckGlyph("month", mg[0], mg[1]),
        ]
        states = _pick(stack)
        if states:
            body.append(f"월운 {lb} {mg}(세운 대비): {_state_text(states, status_ko)}")
    if not body:
        return []
    dm = str(pillars.day.stem)
    legend = [
        str(data["luckLegend"]).format(
            name=s.name, hanja=s.hanja, dayStem=dm, other=s.other, text=s.text,
        )
        for s in named.values()
    ]
    return [str(data["luckHeader"]), *body, *legend, str(data["luckRule"])]


__all__ = [
    "StemPairAsk", "StemPairFact", "StemPairLuckState", "cell", "is_stem_pair_question",
    "stem_pair_ask", "stem_pair_block", "stem_pair_display", "stem_pair_facts",
    "stem_pair_luck_lines", "stem_pair_luck_states", "stem_pair_timeline_rows",
]
