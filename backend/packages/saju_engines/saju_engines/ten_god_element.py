"""십성 × 오행 풀이 층 — 같은 십성도 서 있는 오행에 따라 일하는 방식이 다르다(2026-12-24).

배경(데굴님 제공 정리 글 대조, doc/WORKLOG.md 2026-12-24): 십성은 '무엇을 하는가'(기능), 오행은
'어떤 방식으로 하는가'(발현 방식)다. 점검 결과 오행 결 문장(`element_ten_god_style.json`)은 십성군
글자가 3개 이상일 때만 붙었고(명식의 약 14~16%), 운에서 온 십성에는 한 번도 붙지 않았다. 십성으로
적힌 구조(식상생재 등)와 충·형·파·해·합 줄에는 십성 축과 오행 축이 함께 실리지 않았다.

이 모듈은 세 가지를 만든다 — 모두 일간 오행에서 바로 나오는 계산값이고 문구는 사전에서 고르기만
한다(새 명리 규칙·임계 없음).

1. `element_mode_block` — 질문 주제의 십성군과 질문 기간의 운(대운·세운)에서 온 십성군마다
   "재성 = 水 · 벌고 관리하는 방식: …" 한 줄 + 원국 상태(드러난 자리·세력·역할·월령).
2. `chain_chart_note` — 십성으로 적힌 사슬 구조(식상생재·재극인 등)를 이 명식의 오행 쌍으로 옮긴
   표기("金 식상 → 水 재성 — 흘러 쓰인다"). `structure_patterns` 가 감지 결과에 붙인다.
3. `relation_pair_phrase` — 두 글자 사이 관계(충·형·파·해·합)가 '무엇과 무엇 사이의 일인가'
   ("亥 정재(水) ↔ 巳 정인(火): 돈·현실과 배움·문서·뒷받침 사이 · 오행으로는 水가 火를 누르는
   관계(식힌다)").

4. `luck_stem_role` — 운의 천간이 그 일간에게 하는 십성 역할을 그 글자의 방식으로 적은 화면 문장
   (일간 10 × 운 천간 10, `luck_stem_role.json`). 같은 정재도 戊 일간에게는 癸(조금씩 자주), 己
   일간에게는 壬(굵은 줄기)이다. 오늘의 운세 패널·단식 인용 문단·오행 결 블록이 같이 쓴다.

5. `luck_pillar_pair` — 운 기둥 안에서 천간 군과 지지 군이 그 일간 오행에게 이어지는 모양을 적은
   화면 문장(십성군 순서쌍 25 × 일간 오행 5, `luck_pillar_pair.json`). 같은 '식상+재성' 운도 土
   일간에게는 金→水(다듬은 것이 흘러 돈이 됨), 木 일간에게는 火→土(드러낸 것이 굳어 돈이 됨)다.
   오늘의 운세 패널(접힌 영역)과 단식 인용 문단이 같이 쓴다.

원칙:
- 오행 특성은 십성 해석을 **대체하지 않고** 구체성을 보태는 재료다. 25칸은 해석 후보이지 길흉
  판정표가 아니다 — 유불리는 역할(용·희·기·구신)과 후보 줄이 정한다(판정 우선순위 원칙).
- 오행으로 직업·업종·자산 종류를 정하지 않는다(사전 검사가 그런 낱말을 막고, 블록 사용 규칙이
  다시 금한다).
- 부재를 선언하지 않는다 — 원국에 드러난 글자가 없고 질문 기간에도 들지 않는 군은 줄을 싣지
  않는다. 시주 미상이면 블록을 내지 않는다(미상≠없음).
- 서술 전용이다 — 점수·순위·시기·성립 판정에 개입하지 않는다.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path

from saju_shared_types.constants import (
    BRANCH_ELEMENT,
    STEM_ELEMENT,
    main_hidden_stem,
    season_state,
    ten_god,
)
from saju_shared_types.enums import Branch, Element, Stem
from saju_shared_types.manse_result import ManseV2Result
from saju_shared_types.structure_patterns import DetectedPattern

from .water_dike import pair_verb

_DICTS_DEFAULT = Path(__file__).resolve().parents[3] / "dictionaries"

#: 오행 순서(상생 순) — 일간 오행에서 몇 칸 뒤인지가 십성군을 정한다.
ELEMENT_CYCLE: tuple[str, ...] = ("木", "火", "土", "金", "水")
#: 십성군 순서(상생 순) — 군 키와 한글 이름.
GROUP_KEYS: tuple[str, ...] = ("peer", "output", "wealth", "officer", "resource")
GROUP_NAMES: tuple[str, ...] = ("비겁", "식상", "재성", "관성", "인성")
_KEY_TO_NAME: dict[str, str] = dict(zip(GROUP_KEYS, GROUP_NAMES, strict=True))
_NAME_TO_KEY: dict[str, str] = dict(zip(GROUP_NAMES, GROUP_KEYS, strict=True))
#: 십성 → 십성군 한글 이름.
_GOD_GROUP: dict[str, str] = {
    "비견": "비겁", "겁재": "비겁", "식신": "식상", "상관": "식상", "정재": "재성",
    "편재": "재성", "정관": "관성", "편관": "관성", "정인": "인성", "편인": "인성",
}
#: 일간 표기(관계 줄·사슬 표기) — 일간은 십성이 아니므로 군 이름 자리에 이 낱말을 쓴다.
SELF_LABEL = "일간"

#: 블록을 싣는 질문 도메인 → 주제 십성군(한글 이름). 표에 없는 도메인(관계·건강·이사)은 블록을
#: 내지 않는다 — 그 도메인에서 재성·관성은 사람(배우자)·몸의 뜻으로 읽혀 '일하는 방식' 문장이
#: 맞지 않는다. 종합(general)은 주제 군 없이 질문 기간에 드는 군만 싣는다.
_DOMAIN_GROUPS: dict[str, tuple[str, ...]] = {
    "wealth": ("재성",),
    "career": ("관성", "식상"),
    "education": ("인성",),
    "general": (),
}
#: 사업 사건 — 직업 도메인이어도 주제 군이 재성·식상이다(축 글자 도래 층의 사업 렌즈와 같은 군).
_BUSINESS_EVENTS: frozenset[str] = frozenset({"business_start", "business_expansion"})
_BUSINESS_GROUPS: tuple[str, ...] = ("재성", "식상")

#: 운에서 온 군을 볼 층별 기둥 수 상한 — 넘으면 그 층은 통째로 보지 않는다(여러 해를 묻는 질문에서
#: 다섯 군이 모두 실려 표가 되는 것을 막는다. 축 글자 도래 층과 같은 약속).
MAX_DAEWOON = 2
MAX_YEARS = 3
#: 블록에 싣는 군 줄 상한 — 주제 군 → 세운에 든 군 → 대운에 든 군 순으로 채운다(질문과 닿는 군만
#: 곁들이는 층이라 다섯 군을 모두 늘어놓지 않는다).
MAX_GROUP_LINES = 4

#: 군 줄 하나에 싣는 '그 천간이 오는 모양' 문장 수 상한(일간×운 천간 100칸, `luck_stem_role`).
MAX_STEM_SHAPES = 2

_LAYER_KO: dict[str, str] = {"daewoon": "대운", "sewoon": "세운"}
_POS_KO: dict[str, str] = {"stem": "천간", "branch": "지지"}
_PILLAR_KO: dict[str, str] = {"year": "연", "month": "월", "day": "일", "hour": "시"}
#: 월령 상태 표기 — 엔진 값(`constants.season_state`, 旺相休囚死)을 풀어 쓴 말. 한자 이름은 싣지
#: 않는다(답에 그대로 옮겨질 낱말이 아니다).
_SEASON_KO: dict[str, str] = {
    "wang": "태어난 달과 같은 기운이라 힘이 가장 셈",
    "xiang": "태어난 달이 낳아 주는 기운이라 힘을 받음",
    "xiu": "태어난 달을 낳아 주느라 힘이 빠져 쉼",
    "qiu": "태어난 달을 누르는 쪽이라 힘이 묶임",
    "si": "태어난 달에 눌리는 쪽이라 힘을 쓰기 어려움",
}

ELEMENT_MODE_HEADER = (
    "[십성의 오행 결 — 이 명식에서 그 십성이 일하는 방식(엔진 계산 · 서술 전용 · 점수·판정 아님)] "
    "같은 십성도 어느 오행으로 서 있느냐에 따라 일하는 방식이 다르다. 십성의 뜻은 그대로 두고, "
    "'어떤 방식으로 하는가'를 말할 때 아래 문장을 쓴다."
)
ELEMENT_MODE_RULE = (
    "- 사용 규칙: ①십성의 뜻(재성=돈·성과, 관성=자리·책임 등)을 이 문장으로 바꾸지 말고 "
    "'어떤 방식으로'만 보탤 것. ②오행으로 직업·업종·자산 종류를 정해 말하지 말 것(예: 金 "
    "재성이라고 돈을 다루는 일을 한다고 하지 않는다). ③이 줄은 길흉·시기·사건의 근거가 아니다 — "
    "유불리는 역할"
    "(용신·희신·기신·구신)과 후보 줄이 정한다. ④원국에 드러난 글자가 없거나 세력이 낮은 십성은 이 "
    "방식이 평소에는 뚜렷하지 않고, 운에서 그 글자가 드는 때 드러나기 쉽다고 말할 것. ⑤질문과 닿는 "
    "십성만 한두 문장으로 곁들이고 줄을 나열하지 말 것."
)
CHAIN_NOTE_LEGEND_HEAD = (
    "[이 명식: …] 읽는 법 — 십성으로 적힌 구조를 이 명식의 오행으로 옮긴 것이다. 같은 구조라도 "
    "오행 쌍에 따라 이어지는 모양이 다르니, 그 구조를 설명할 때 이 모양을 한 번 곁들일 것"
    "(성립·길흉의 근거 아님): "
)


@lru_cache(maxsize=16)
def _load(name: str, dictionaries_dir: Path = _DICTS_DEFAULT) -> dict:
    """해석 사전 한 개를 읽는다(프로세스 캐시)."""
    path = dictionaries_dir / "interpretations" / name
    data: dict = json.loads(path.read_text(encoding="utf-8"))
    return data


def element_modes() -> dict[tuple[str, str], str]:
    """(오행, 십성군 이름) → 일하는 방식 문장(`element_ten_god_style.json` 의 mode 칸)."""
    return {
        (it["element"], it["group"]): it["mode"]
        for it in _load("element_ten_god_style.json")["items"]
    }


def mode_labels() -> dict[str, str]:
    """십성군 이름 → mode 칸 머리("벌고 관리하는 방식" 등)."""
    labels: dict[str, str] = _load("element_ten_god_style.json")["modeLabels"]
    return labels


def pair_flows() -> dict[tuple[str, str], dict]:
    """(앞 오행, 뒤 오행) → 오행 쌍 결 항목(`element_pair_flow.json`) — 生 5쌍·克 5쌍."""
    return {(it["from"], it["to"]): it for it in _load("element_pair_flow.json")["items"]}


def group_pair_texts() -> dict[frozenset[str], str]:
    """순서 없는 십성군 쌍 → '무엇과 무엇 사이의 일인가' 문장(`relation_ten_god_pairs.json`)."""
    return {
        frozenset(it["groups"]): it["text"]
        for it in _load("relation_ten_god_pairs.json")["items"]
    }


@lru_cache(maxsize=1)
def luck_stem_roles() -> dict[tuple[str, str], str]:
    """(일간, 운 천간) → 운 천간 역할 문장(`luck_stem_role.json` — 일간 10 × 운 천간 10)."""
    return {(it["day"], it["stem"]): it["text"] for it in _load("luck_stem_role.json")["items"]}


def luck_stem_role(day_master: Stem | str, stem: Stem | str) -> str | None:
    """운의 천간이 그 일간에게 하는 십성 역할을 그 글자의 방식으로 적은 문장 — 없으면 None.

    한 칸은 십성의 기능(정·편 고정) + 오행의 방식 + 글자의 크기·방향을 함께 적은 것이다. 같은
    글자도 일간에 따라 역할이 다르고(壬 = 己 일간의 정재·戊 일간의 편재), 같은 십성도 일간에 따라
    글자가 다르다(정재 = 戊 일간의 癸·己 일간의 壬). 화면에 그대로 나가는 해요체 문장이며 좋고
    나쁨을 가르지 않는다(서술 전용).
    """
    key = (str(getattr(day_master, "value", day_master)), str(getattr(stem, "value", stem)))
    return luck_stem_roles().get(key)


def luck_pillar_pairs() -> dict[tuple[str, str, str], str]:
    """(일간 오행, 운 천간 군, 운 지지 군) → 운 기둥 안의 쌍 문장(`luck_pillar_pair.json` 125칸)."""
    return {
        (it["day"], it["stemGroup"], it["branchGroup"]): it["text"]
        for it in _load("luck_pillar_pair.json")["items"]
    }


def luck_pillar_pair(day_element: str, stem_group: str, branch_group: str) -> str | None:
    """운의 천간 군과 지지 군이 그 일간 오행에게 이어지는 모양 한 문장 — 없으면 None.

    십성군 쌍의 뜻(식상+재성 = 벌인 일이 돈으로)은 일간과 무관하게 같지만, 두 군이 서는 오행은
    일간 오행이 정한다(土 일간 = 金→水, 木 일간 = 火→土). 이 문장은 그 오행 쌍의 모양을 싣는다.
    화면에 그대로 나가는 해요체 문장이며 좋고 나쁨을 가르지 않는다(서술 전용).

    Args:
        day_element: 일간 오행(한자 한 글자).
        stem_group: 운 천간의 십성군 이름(비겁·식상·재성·관성·인성).
        branch_group: 운 지지 본기의 십성군 이름.
    """
    return luck_pillar_pairs().get((day_element, stem_group, branch_group))


def group_element(day_element: str, group: str) -> str | None:
    """일간 오행 기준으로 그 십성군(한글 이름)이 서는 오행. 모르는 값이면 None."""
    if day_element not in ELEMENT_CYCLE or group not in GROUP_NAMES:
        return None
    step = GROUP_NAMES.index(group)
    return ELEMENT_CYCLE[(ELEMENT_CYCLE.index(day_element) + step) % 5]


def element_flow(a: str, b: str) -> tuple[str, str, dict] | None:
    """두 오행 사이의 생극 — (앞 오행, 뒤 오행, 사전 항목). 같은 오행이거나 모르는 값이면 None.

    방향은 오행이 정한다: a 가 b 를 낳거나 누르면 (a, b), 반대면 (b, a).
    """
    flows = pair_flows()
    if (a, b) in flows:
        return a, b, flows[(a, b)]
    if (b, a) in flows:
        return b, a, flows[(b, a)]
    return None


# ── 2. 십성 사슬 구조 → 이 명식의 오행 쌍 ─────────────────────────────────────────

#: 사전 관계식(`structure`)의 낱말 → 십성군 이름(또는 일간). 긴 낱말부터 찾는다.
_STRUCTURE_TOKENS: tuple[tuple[str, str], ...] = (
    ("day_master", SELF_LABEL), ("DM", SELF_LABEL),
    ("SHANGGUAN", "식상"), ("SHISHEN", "식상"), ("output", "식상"),
    ("ZHENGCAI", "재성"), ("PIANCAI", "재성"), ("wealth", "재성"),
    ("ZHENGGUAN", "관성"), ("QISHA", "관성"), ("authority", "관성"),
    ("ZHENGYIN", "인성"), ("PIANYIN", "인성"), ("resource", "인성"),
    ("BIJIAN", "비겁"), ("JIECAI", "비겁"), ("peer", "비겁"),
)
_CHAIN_SPLIT = re.compile(r"->| X ")


def _segment_group(segment: str) -> str | None:
    """관계식 한 마디에서 십성군 이름(또는 일간)을 찾는다. 낱말이 없거나 둘 이상이면 None."""
    segment = segment.split(",")[0]  # 쉼표 뒤는 덧붙인 조건("…, DM weak")이라 마디가 아니다
    found = list(dict.fromkeys(name for token, name in _STRUCTURE_TOKENS if token in segment))
    return found[0] if len(found) == 1 else None


def chain_chart_note(structure: str, family: Sequence[str], day_element: str) -> str:
    """십성으로 적힌 사슬 구조를 이 명식의 오행 쌍으로 옮긴 표기.

    사전 관계식에 `->`(낳음) 또는 ` X `(누름)로 이어진 십성군 마디가 둘 이상인 구조에만 붙인다.
    마디마다 일간 오행에서 그 군의 오행을 구하고, 이웃한 두 마디의 오행 생극을 오행 쌍 사전의
    낱말로 적는다. 방향은 오행이 정한다(누르는 쪽이 앞). 오행으로 적힌 구조(`element_image`)는
    `structure_patterns.element_chart_note` 가 맡으므로 여기서는 붙이지 않는다.

    Args:
        structure: 사전의 정규화 관계식(예: "output -> wealth", "wealth X resource").
        family: 사전 항목의 계열 목록.
        day_element: 일간 오행 글자. 그 밖의 값이면 빈 문자열.

    Returns:
        "金 식상 → 水 재성 — 흘러 쓰인다" 꼴(마디가 셋 이상이면 " · "로 잇는다). 누르는 쌍은
        "火 비겁 → 金 재성 — 달군다(지나치면 녹는다)". 붙일 것이 없으면 빈 문자열.
    """
    if day_element not in ELEMENT_CYCLE or "element_image" in family:
        return ""
    if "->" not in structure and " X " not in structure:
        return ""
    groups = [_segment_group(seg) for seg in _CHAIN_SPLIT.split(structure)]
    if len(groups) < 2 or any(g is None for g in groups):
        return ""
    legs: list[str] = []
    for left, right in zip(groups, groups[1:], strict=False):
        assert left is not None and right is not None
        ea = group_element(day_element, "비겁" if left == SELF_LABEL else left)
        eb = group_element(day_element, "비겁" if right == SELF_LABEL else right)
        if ea is None or eb is None:
            return ""
        flow = element_flow(ea, eb)
        if flow is None:  # 같은 오행(같은 군끼리) — 옮길 생극이 없다
            return ""
        src, dst, item = flow
        a, b = (left, right) if src == ea else (right, left)
        tail = f"{item['verb']}(지나치면 {item['over']})" if item.get("over") else item["verb"]
        legs.append(f"{src} {a} → {dst} {b} — {tail}")
    return " · ".join(dict.fromkeys(legs))


_NOTE_PAIR = re.compile(r"([木火土金水]) \S+ → ([木火土金水]) ")


def chain_note_legend(patterns: Sequence[DetectedPattern]) -> str | None:
    """구조 패턴 블록 끝에 붙이는 읽는 법 한 줄 — 실린 사슬 표기에 나온 오행 쌍의 뜻만 모은다.

    사슬 표기(`chart_note` 에 '→'가 있는 것)가 하나도 없으면 None.
    """
    flows = pair_flows()
    parts: list[str] = []
    for p in patterns:
        for src, dst in _NOTE_PAIR.findall(p.chart_note or ""):
            item = flows.get((src, dst))
            if item is None:
                continue
            part = f"{src}→{dst} {item['verb']} = {item['text'].rstrip('.')}"
            if part not in parts:
                parts.append(part)
    if not parts:
        return None
    return CHAIN_NOTE_LEGEND_HEAD + " / ".join(parts)


# ── 3. 두 글자 관계 → 무엇과 무엇 사이의 일인가 ─────────────────────────────────────

#: 오행 글자 뒤 조사(읽기: 목·화·토·금·수) — "水가 火를 누르는 관계".
_SUBJECT_JOSA: dict[str, str] = {"木": "이", "火": "가", "土": "가", "金": "이", "水": "가"}
_OBJECT_JOSA: dict[str, str] = {"木": "을", "火": "를", "土": "를", "金": "을", "水": "를"}
#: 십성 쌍 구절을 붙이는 관계 종류(엔진 relation_type) — 서로 다른 두 글자 사이의 관계만.
PAIR_PHRASE_RELATIONS: frozenset[str] = frozenset({
    "clash", "punishment", "break", "harm", "six_combination", "stem_combination", "stem_clash",
})


def _glyph_fact(day_master: str, glyph: str, is_self: bool) -> tuple[str, str, str] | None:
    """글자 하나 → (십성 또는 '일간', 십성군 이름 또는 '일간', 오행). 모르는 글자면 None."""
    try:
        dm = Stem(day_master)
        if glyph in {s.value for s in Stem}:
            stem = Stem(glyph)
            element = str(STEM_ELEMENT[stem].value)
            if is_self:
                return SELF_LABEL, SELF_LABEL, element
            god = str(ten_god(dm, stem).value)
        else:
            branch = Branch(glyph)
            element = str(BRANCH_ELEMENT[branch].value)
            god = str(ten_god(dm, main_hidden_stem(branch)).value)
    except (ValueError, KeyError):
        return None
    group = _GOD_GROUP.get(god)
    return (god, group, element) if group is not None else None


def relation_pair_phrase(
    day_master: str,
    members: Sequence[str],
    *,
    self_index: int | None = None,
) -> str:
    """두 글자 사이 관계의 십성·오행 구절.

    예: "亥 정재(水) ↔ 巳 정인(火): 돈·현실과 … 사이 · 오행으로는 水가 火를 누르는 관계(식힌다)".

    두 글자의 십성은 일간 기준 계산값이다(지지는 본기). 일간이 낀 관계는 그 글자를 '일간'으로 적고
    십성군 쌍 문장은 붙이지 않는다(쌍 문장은 십성군끼리의 일을 말한다 — 일간은 십성이 아니다).
    오행이 같은 두 글자는 오행 구절을 붙이지 않는다.
    土가 水를 누르는 쌍은 흙 글자의 둑 구실을 적는다(제방 층 — "丑 … ↔ 子 …: … 土가 水를 누르는
    관계(물을 품어 막지 못한다)").

    Args:
        day_master: 일간 천간 글자.
        members: 관계의 두 글자(천간 둘 또는 지지 둘).
        self_index: members 중 일간 자신인 글자의 위치(없으면 None).

    Returns:
        구절 문자열. 글자가 둘이 아니거나 같은 글자이거나 모르는 글자면 빈 문자열.
    """
    if len(members) != 2 or members[0] == members[1]:
        return ""
    facts = [_glyph_fact(day_master, g, self_index == i) for i, g in enumerate(members)]
    if facts[0] is None or facts[1] is None:
        return ""
    (god_a, grp_a, el_a), (god_b, grp_b, el_b) = facts[0], facts[1]
    head = f"{members[0]} {god_a}({el_a}) ↔ {members[1]} {god_b}({el_b})"
    parts: list[str] = []
    if SELF_LABEL not in (grp_a, grp_b):
        text = group_pair_texts().get(frozenset((grp_a, grp_b)))
        if text:
            parts.append(text.rstrip("."))
    flow = element_flow(el_a, el_b)
    if flow is not None:
        src, dst, item = flow
        how = "낳는" if item["kind"] == "generate" else "누르는"
        pair = f"{src}{_SUBJECT_JOSA[src]} {dst}{_OBJECT_JOSA[dst]}"
        verb = str(item["verb"])
        if (src, dst) == ("土", "水"):
            # 제방 층(2026-12-25) — 같은 土라도 글자마다 물을 막는 구실이 다르다(戊·戌 = 둑,
            # 未 = 약한 흙둑, 辰·丑 = 물을 품어 막지 못한다). 등급이 없는 글자(己)·플래그 OFF 는
            # 종전 낱말 그대로.
            earth_glyph = members[0] if el_a == "土" else members[1]
            verb = pair_verb(earth_glyph) or verb
        parts.append(f"오행으로는 {pair} {how} 관계({verb})")
    if not parts:
        return head
    return f"{head}: " + " · ".join(parts)


# ── 1. 십성의 오행 결 블록 ───────────────────────────────────────────────────────


def topic_groups(domain: str | None, event_key: str | None = None) -> tuple[str, ...] | None:
    """질문 도메인·사건 키 → 주제 십성군(한글 이름). 블록을 내지 않는 도메인이면 None.

    Args:
        domain: 질문 도메인 값(`Domain.value`).
        event_key: 의도 사건 키(없으면 None) — 사업 사건이면 재성·식상.
    """
    if domain not in _DOMAIN_GROUPS:
        return None
    if event_key in _BUSINESS_EVENTS:
        return _BUSINESS_GROUPS
    return _DOMAIN_GROUPS[domain]


def _visible_positions(result: ManseV2Result, group: str) -> list[str]:
    """원국에서 그 군의 글자가 드러난 자리 — "월간 丁(편인)" 꼴(천간 → 지지 본기, 일간 제외)."""
    pillars = result.pillars
    if pillars is None:
        return []
    out: list[str] = []
    for kind, suffix in (("stem", "간"), ("branch", "지")):
        for name in ("year", "month", "day", "hour"):
            pillar = getattr(pillars, name)
            if pillar is None or (kind == "stem" and name == "day"):
                continue
            glyph = str(pillar.stem if kind == "stem" else pillar.branch)
            god = str(pillar.stem_ten_god if kind == "stem" else pillar.branch_main_ten_god)
            if _GOD_GROUP.get(god) == group:
                out.append(f"{_PILLAR_KO[name]}{suffix} {glyph}({god})")
    return out


def element_mode_block(
    result: ManseV2Result,
    periods: Sequence[tuple[str, str]],
    domain: str | None,
    *,
    event_key: str | None = None,
    natal_patterns: Sequence[DetectedPattern] | None = None,
    groups: Sequence[str] | None = None,
) -> list[str]:
    """십성의 오행 결 블록(채팅 말미·리포트 섹션 공용) — 실을 줄이 없으면 빈 목록.

    대상 군 = 질문 주제의 십성군(`topic_groups`) + 질문 기간의 대운·세운으로 드는 십성군. 그중
    원국에 드러난 글자가 있거나 질문 기간에 드는 군만 줄로 싣는다(부재를 선언하지 않는다).

    Args:
        result: 본인 명식.
        periods: (기간 라벨, 운 간지) — `hidden_latent_activation.luck_units` 와 같은 약속. 빈
            목록이면 원국 줄만 만든다.
        domain: 질문·섹션 도메인 값. 표에 없는 도메인이면 빈 목록.
        event_key: 의도 사건 키(없으면 None).
        natal_patterns: 원국 감지 패턴(이미 구해 둔 값이 있으면 넘긴다).
        groups: 주제 십성군(한글 이름)을 직접 정한다 — 한 섹션이 두 주제를 함께 다룰 때(총운
            F-06c 적성·일하는 방식·재물 그릇 = 관성·식상·재성). 주면 domain·event_key 는 보지
            않는다. 모르는 이름이 섞이면 빈 목록.

    Returns:
        머리말 + 군별 줄 + 사용 규칙. 군별 줄이 없으면 빈 목록.
    """
    from .hidden_latent_activation import luck_units  # 지역 import(순환 방지)
    from .luck_structure_tags import natal_structure_profile
    from .structure_patterns import detect_structure_patterns

    topics: tuple[str, ...] | None
    if groups is not None:
        topics = tuple(groups) if all(g in GROUP_NAMES for g in groups) else None
    else:
        topics = topic_groups(domain, event_key)
    if topics is None or result.pillars is None or result.pillars.hour is None:
        return []
    patterns = list(natal_patterns) if natal_patterns is not None else list(
        detect_structure_patterns(result)
    )
    profile = natal_structure_profile(result, patterns)
    if profile is None:
        return []
    day_element = str(result.pillars.day.stem_element)
    if day_element not in ELEMENT_CYCLE:
        return []

    # 질문 기간의 대운·세운에 든 글자 → 군별 도래 자리.
    arrivals: dict[str, list[str]] = {}
    arrival_stems: dict[str, list[str]] = {}  # 군 → 그 기간에 든 천간 글자(든 순서, 중복 없음)
    by_layer: dict[str, list] = {"sewoon": [], "daewoon": []}  # 세운에 든 군을 먼저 싣는다
    for u in luck_units(result, list(periods)) if periods else []:
        if u.layer in by_layer:
            by_layer[u.layer].append(u)
    caps = {"daewoon": MAX_DAEWOON, "sewoon": MAX_YEARS}
    for layer, units in by_layer.items():
        if len(units) > caps[layer]:
            continue
        for u in sorted(units, key=lambda x: x.label):
            if len(u.ganji) < 2:
                continue
            for pos, glyph in (("stem", u.ganji[0]), ("branch", u.ganji[1])):
                fact = _glyph_fact(profile.day_master, glyph, False)
                if fact is None:
                    continue
                god, group, _el = fact
                arrivals.setdefault(group, []).append(
                    f"{_LAYER_KO[layer]} {u.label} {_POS_KO[pos]} {glyph}({god})"
                )
                if pos == "stem" and glyph not in arrival_stems.setdefault(group, []):
                    arrival_stems[group].append(glyph)

    modes, labels = element_modes(), mode_labels()
    month_branch = str(result.pillars.month.branch)
    targets = [*topics, *(g for g in arrivals if g not in topics)]  # arrivals = 든 순서
    lines: list[str] = []
    for group in targets:
        key = _NAME_TO_KEY[group]
        element = group_element(day_element, group)
        visible = _visible_positions(result, group)
        came = arrivals.get(group, [])
        if element is None or (not visible and not came):
            continue
        mode = modes.get((element, group))
        if not mode:
            continue
        share = f"세력 {profile.group_share.get(key, 0.0):.0f}%"
        natal = (
            f"드러난 자리 {'·'.join(visible)} · {share}" if visible
            else f"드러난 글자 없음({share})"
        )
        role = profile.role_of(key)
        if role:
            natal += f" · {role}"
        try:
            season = _SEASON_KO.get(season_state(Element(element), Branch(month_branch)), "")
        except (ValueError, KeyError):
            season = ""
        if season:
            natal += f" · 월령: {season}"
        line = f"{group} = {element} · {labels.get(group, '일하는 방식')}: {mode} · 원국: {natal}"
        if came:
            line += " · 이 기간에 드는 자리: " + "·".join(came)
            shapes = [
                f"{glyph} — {text}"
                for glyph in arrival_stems.get(group, [])[:MAX_STEM_SHAPES]
                if (text := luck_stem_role(profile.day_master, glyph))
            ]
            if shapes:
                line += " · 그 천간이 오는 모양: " + " / ".join(shapes)
        lines.append(line)
        if len(lines) >= MAX_GROUP_LINES:
            break
    if not lines:
        return []
    return [ELEMENT_MODE_HEADER, *lines, ELEMENT_MODE_RULE]
