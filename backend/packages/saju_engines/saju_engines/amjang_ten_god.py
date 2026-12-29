"""암장 십성 층 — 암재·암관·암인·암식·암비의 원국 풀이(2026-12-29, 서술 전용).

배경(doc/v2_2/EXTERNAL_TEXT_GAP_AMJANG_TEN_GOD.md): 지장간에만 숨은 십성은 종전에 '언제 드러나는가'
(지장간 잠복 십성 발현 층)만 판정했고, 원국에서 그것이 무슨 뜻인지는 문장이 없었다. 그래서
"암재가 있다는데 무슨 뜻이야?"·"숨은 재능이 뭐야?" 같은 질문에 엔진 근거 없이 답이 나갔다.

정의(데굴님 결정 2026-12-29 "좁게 잡아"):
- **암장 십성군** = 그 십성군이 원국 천간(일간 제외)과 지지 본기에 없고 지장간 중기·여기에만 있는
  경우. 판정은 `hidden_latent_activation.natal_hidden_latents` 를 그대로 쓴다(새 판정 없음).
- 이름은 십성군 단위다 — 재성 = 암재(暗財), 관성 = 암관(暗官), 인성 = 암인(暗印), 식상 = 암식(暗食),
  비겁 = 암비(暗比). 문구는 십성 단위 10칸(정·편을 한 칸에 묶지 않는다).
- 시주 미상이면 판정하지 않는다(미상 ≠ 없음). 물은 질문에만 '확정하지 않는다' 줄을 싣는다.

무작위 2만 명식 기준 십성군마다 약 17%, 한 군 이상 해당 67% — 흔한 조건이라 문구는 가능성형이고
길흉 표지를 싣지 않는다(길흉은 용신·기신 역할이 정한다).

배우자 줄(데굴님 결정 2026-12-29 "숨겨진 애인, 비밀 연애라고 직접 서술"): 남성 명식의 암재·여성
명식의 암관에는 이름을 돌려 말하지 않는 주의형 줄을 덧붙인다. 관계 질문·그것을 물은 질문·리포트
관계 성향 섹션에만 싣는다(재물·직업 질문에는 싣지 않는다). 성별을 모르면 싣지 않는다.

순수 함수다. 점수·사건 선발·시기 판정에 관여하지 않는다. 채팅 말미 블록, 리포트 성향 섹션, 만세력
화면(`amjang_display`)이 같은 판정을 쓴다.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from saju_shared_types.amjang import AmjangHost, AmjangTenGod
from saju_shared_types.manse_result import ManseV2Result

from .hidden_latent_activation import HiddenLatent, natal_hidden_latents
from .ten_god_element import GROUP_NAMES, topic_groups

_DICT_PATH = (
    Path(__file__).resolve().parents[3]
    / "dictionaries" / "interpretations" / "amjang_ten_god_text.json"
)

#: 십성군 → (암장 이름, 한자).
AMJANG_NAMES: dict[str, tuple[str, str]] = {
    "재성": ("암재", "暗財"), "관성": ("암관", "暗官"), "인성": ("암인", "暗印"),
    "식상": ("암식", "暗食"), "비겁": ("암비", "暗比"),
}
#: 블록·화면에 싣는 군 순서(데굴님 제공 표의 순서).
_ORDER: tuple[str, ...] = ("재성", "관성", "인성", "식상", "비겁")
_GOD_GROUP: dict[str, str] = {
    "비견": "비겁", "겁재": "비겁", "식신": "식상", "상관": "식상",
    "편재": "재성", "정재": "재성", "편관": "관성", "정관": "관성",
    "편인": "인성", "정인": "인성",
}
#: 성별 → 배우자성 십성군.
_PARTNER_GROUP: dict[str, str] = {"male": "재성", "female": "관성"}
_POS_KO: dict[str, str] = {"year": "연지", "month": "월지", "day": "일지", "hour": "시지"}
_STAGE_KO: dict[str, str] = {"middle": "중기", "residual": "여기"}

# ── 질문 표지 ────────────────────────────────────────────────────────────────────
# 이름으로 물은 질문. '암인가요'(병을 묻는 말)·'암 재발'·'암 관련' 같은 말에 걸리지 않게 앞에 한글이
# 붙지 않고 뒤에 조사·문장 끝이 올 때만 본다. 받침이 있는 이름(암관·암인·암식)은 받침 뒤 조사만,
# '암인'은 띄어 쓴 꼴('암인 것 같아')을 받지 않고, '암식'은 '암식이요법'을 받지 않는다.
_TERM_RES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("재성", re.compile(r"(?<![가-힣])암재(?=[가는도를와의만이랑]|\s|[?!.,]|$)|暗財")),
    ("관성", re.compile(r"(?<![가-힣])암관(?=[이은도을과의만]|\s*[?!.,]|\s+(?:있|없|뜻)|$)|暗官")),
    ("인성", re.compile(r"(?<![가-힣])암인(?=[이은도을과의만]|\s+(?:있|없|뜻)|$)|暗印")),
    ("식상", re.compile(
        r"(?<![가-힣])암식(?!이요)(?=[이은도을과의만]|\s*[?!.,]|\s+(?:있|없|뜻)|$)|暗食"
    )),
    ("비겁", re.compile(r"(?<![가-힣])암비(?=[가는도를와의만]|\s*[?!.,]|\s+(?:있|없|뜻)|$)|暗比")),
)
_HIDDEN = r"숨(?:은|겨진|겨\s*둔|겨\s*놓은|어\s*있는|긴)"
# 내용으로 물은 질문 — '숨은 재물'·'숨은 재능'처럼 무엇이 숨어 있는지를 말한 경우.
_CONTENT_RES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("재성", re.compile(_HIDDEN + r"\s*(?:재물|돈|재산|재복|재성)|비자금")),
    ("관성", re.compile(_HIDDEN + r"\s*(?:명예|권력|조력자|관성|관운)")),
    ("인성", re.compile(_HIDDEN + r"\s*(?:귀인|후원자|스승|인성|학식)")),
    ("식상", re.compile(_HIDDEN + r"\s*(?:재능|재주|끼|솜씨|식상)")),
    ("비겁", re.compile(_HIDDEN + r"\s*(?:경쟁자|동업자|라이벌|비겁)")),
)
#: 숨은 이성 인연을 물은 질문 — 성별의 배우자성 군으로 푼다.
_PARTNER_RE = re.compile(_HIDDEN + r"\s*(?:애인|연인|여자|남자|이성)|비밀\s*연애")
#: 군을 가리지 않고 암장 전체를 물은 질문.
_GENERIC_RE = re.compile(
    r"암장\s*(?:십성|된|이|은|도|을)|지장간에\s*(?:숨|감춰|감추)|지장간\s*속에?\s*(?:숨|뭐|무엇|어떤)"
)


@dataclass(frozen=True)
class AmjangAsk:
    """암장 십성을 물은 질문의 대상.

    Attributes:
        groups: 물은 십성군(표 순서). 비어 있으면 배우자 쪽만 물은 질문이다.
        partner: 숨은 이성 인연을 물었는가(성별의 배우자성 군을 더한다).
        named: 암재·암관을 이름으로 물었는가(배우자 줄을 함께 싣는다).
    """

    groups: tuple[str, ...]
    partner: bool
    named: bool


def amjang_ask(question: str) -> AmjangAsk | None:
    """질문이 암장 십성을 물었는지 문자열 표지로 판정한다(아니면 None).

    질문 분류 결과에 기대지 않는다 — 분류는 환경에 따라 달라질 수 있다. 병을 묻는 말('위암인가요'·
    '암 재발'·'암인 것 같아')은 이름 정규식의 앞뒤 조건이 걸러 낸다.

    Args:
        question: 사용자 질문.

    Returns:
        물은 대상. 표지가 없으면 None.
    """
    named = [g for g, rx in _TERM_RES if rx.search(question)]
    content = [g for g, rx in _CONTENT_RES if rx.search(question)]
    partner = bool(_PARTNER_RE.search(question))
    picked = [g for g in _ORDER if g in named or g in content]
    if not picked and not partner:
        if not _GENERIC_RE.search(question):
            return None
        picked = list(_ORDER)
    return AmjangAsk(groups=tuple(picked), partner=partner, named=bool(named))


def is_amjang_question(question: str) -> bool:
    """암장 십성을 물은 질문인가(`amjang_ask` 의 참·거짓)."""
    return amjang_ask(question) is not None


# ── 판정 ────────────────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class AmjangFact:
    """원국에서 성립한 암장 글자 하나.

    Attributes:
        group: 십성군.
        name: 암장 이름(암재·암관·암인·암식·암비).
        hanja: 한자 이름.
        stem: 숨은 글자(한자).
        ten_god: 그 글자의 십성.
        hosts: (자리, 지지, 단계 middle|residual) — 여러 지지에 있으면 모두.
        text: 사전 문구(십성 단위).
    """

    group: str
    name: str
    hanja: str
    stem: str
    ten_god: str
    hosts: tuple[tuple[str, str, str], ...]
    text: str

    @property
    def spot(self) -> str:
        """자리 표기 — "丑(월지) 중기 辛(편재)" 꼴."""
        where = "·".join(
            f"{branch}({_POS_KO[pos]}) {_STAGE_KO.get(stage, stage)}"
            for pos, branch, stage in self.hosts
        )
        return f"{where} {self.stem}({self.ten_god})"

    @property
    def line(self) -> str:
        """프롬프트 한 줄."""
        return f"- {self.name}({self.hanja}) — {self.spot}: {self.text}"


@lru_cache(maxsize=1)
def _dictionary() -> dict:
    """암장 십성 사전(프로세스 캐시)."""
    data: dict = json.loads(_DICT_PATH.read_text(encoding="utf-8"))
    return data


def _texts() -> dict[str, str]:
    return {str(it["tenGod"]): str(it["text"]) for it in _dictionary()["items"]}


def _fact(latent: HiddenLatent, texts: dict[str, str]) -> AmjangFact:
    name, hanja = AMJANG_NAMES[latent.group]
    return AmjangFact(
        group=latent.group, name=name, hanja=hanja, stem=latent.stem, ten_god=latent.ten_god,
        hosts=latent.hosts, text=texts[latent.ten_god],
    )


def amjang_facts(result: ManseV2Result) -> list[AmjangFact]:
    """원국의 암장 글자 목록 — 표 순서(재성 → 관성 → 인성 → 식상 → 비겁), 군 안에서는 원국 자리 순.

    Args:
        result: 대상 명식.

    Returns:
        암장 글자 목록. 기둥이 없거나 시주 미상이면 빈 목록(미상 ≠ 없음).
    """
    texts = _texts()
    facts = [_fact(lt, texts) for lt in natal_hidden_latents(result)]
    facts.sort(key=lambda f: _ORDER.index(f.group))  # 안정 정렬 — 군 안의 자리 순은 그대로
    return facts


def group_states(result: ManseV2Result) -> dict[str, str] | None:
    """다섯 십성군이 원국의 어느 층에 있는지 — 물은 질문의 [십성군 상태] 줄에 쓴다.

    Args:
        result: 대상 명식.

    Returns:
        {십성군: 상태 문구}. 기둥이 없거나 시주 미상이면 None(확정하지 않는다).
    """
    p = result.pillars
    if p is None or p.hour is None:
        return None
    pillars = (("year", p.year), ("month", p.month), ("day", p.day), ("hour", p.hour))
    stem_groups: set[str] = set()
    main_groups: set[str] = set()
    for pos, pil in pillars:
        if pos != "day" and pil.stem_ten_god in _GOD_GROUP:
            stem_groups.add(_GOD_GROUP[pil.stem_ten_god])
        if pil.branch_main_ten_god in _GOD_GROUP:
            main_groups.add(_GOD_GROUP[pil.branch_main_ten_god])
    deep = {f.group for f in amjang_facts(result)}
    out: dict[str, str] = {}
    for group in _ORDER:
        if group in stem_groups and group in main_groups:
            out[group] = "천간과 지지 본기에 드러남"
        elif group in stem_groups:
            out[group] = "천간에 드러남"
        elif group in main_groups:
            out[group] = "지지 본기에 있음"
        elif group in deep:
            out[group] = f"지장간 중기·여기에만 숨음 = {AMJANG_NAMES[group][0]}"
        else:
            out[group] = "지장간에도 없음"
    return out


def partner_group(result: ManseV2Result) -> str | None:
    """성별의 배우자성 십성군(남 재성·여 관성) — 성별을 모르면 None."""
    gender = str((result.input_summary or {}).get("gender") or "")
    return _PARTNER_GROUP.get(gender)


def partner_line(result: ManseV2Result, group: str) -> str | None:
    """그 군이 이 명식의 배우자성이면 배우자 줄(주의형) — 아니면 None."""
    gender = str((result.input_summary or {}).get("gender") or "")
    for it in _dictionary()["partnerLines"]:
        if it["sex"] == gender and it["group"] == group:
            return str(it["text"])
    return None


def amjang_block(
    result: ManseV2Result,
    domain: str | None,
    *,
    event_key: str | None = None,
    groups: Sequence[str] | None = None,
    all_groups: bool = False,
    ask: AmjangAsk | None = None,
    partner: bool = False,
) -> list[str]:
    """암장 십성 블록(채팅 말미·리포트 성향 섹션 공용) — 실을 줄이 없으면 빈 목록.

    대상 군: 물은 질문이면 물은 군, 성향 질문(`all_groups`)이면 다섯 군, `groups` 를 주면 그 군,
    관계 영역이면 성별의 배우자성 군, 그 밖에는 십성 자리 층과 같은 주제 표
    (`ten_god_element.topic_groups` — 재물 = 재성, 직업 = 관성·식상, 사업 = 재성·식상, 학업 = 인성).

    Args:
        result: 대상 명식.
        domain: 질문·섹션 도메인 값.
        event_key: 의도 사건 키(사업 사건이면 재성·식상).
        groups: 주제 십성군을 직접 정한다(총운 F-06c). 모르는 이름이 섞이면 빈 목록.
        all_groups: 참이면 다섯 군 모두(성향 질문).
        ask: 암장 십성을 물은 질문의 대상(`amjang_ask`). 주면 [십성군 상태] 줄과 답의 틀을 함께
            싣고, 해당 글자가 없어도 블록을 낸다(없다는 사실이 답이다).
        partner: 배우자 줄(숨겨진 애인·비밀 연애 주의형)을 싣는가. 관계 영역과 배우자 쪽을 물은
            질문·이름으로 물은 질문은 이 값과 무관하게 싣는다.

    Returns:
        머리말 + (물은 질문이면 상태 줄) + 글자별 줄 + (물은 군이 암장이 아니면 낱말 뜻 줄) +
        사용 규칙 (+ 답의 틀). 없으면 빈 목록.
    """
    data = _dictionary()
    pillars = result.pillars
    if pillars is None:
        return []
    if pillars.hour is None:
        return [str(data["hourUnknown"])] if ask is not None else []
    spouse = partner_group(result)
    topics: tuple[str, ...] | None
    if ask is not None:
        picked = set(ask.groups)
        if ask.partner and spouse is not None:
            picked.add(spouse)
        topics = tuple(g for g in _ORDER if g in picked)
    elif all_groups:
        topics = GROUP_NAMES
    elif groups is not None:
        topics = tuple(groups) if all(g in GROUP_NAMES for g in groups) else None
    elif domain == "relationship":
        topics = (spouse,) if spouse is not None else None
    else:
        topics = topic_groups(domain, event_key)
    if not topics:
        return []
    facts = [f for f in amjang_facts(result) if f.group in topics]
    if not facts and ask is None:
        return []
    with_partner = partner or domain == "relationship" or (
        ask is not None and (ask.partner or ask.named)
    )
    lines: list[str] = [str(data["header"])]
    if ask is not None:
        states = group_states(result) or {}
        lines.append(
            "[십성군 상태] " + " / ".join(f"{g} = {states[g]}" for g in topics if g in states)
        )
    # 관계 영역(물은 질문 아님)과 숨은 이성 인연만 물은 질문에서는 재물·명예 문장 대신 자리와
    # 배우자 줄만 싣는다 — 연애 질문에 '부수입' 문장이 섞이지 않게 한다.
    partner_only = (ask is None and domain == "relationship") or (
        ask is not None and not ask.groups and ask.partner
    )
    seen_partner: set[str] = set()
    for fact in facts:
        extra = None
        if with_partner and fact.group == spouse and fact.group not in seen_partner:
            seen_partner.add(fact.group)
            extra = partner_line(result, fact.group)
        if partner_only:
            if extra:
                lines.append(f"- {fact.name}({fact.hanja}) — {fact.spot}: {extra}")
            continue
        lines.append(fact.line)
        if extra:
            lines.append(f"  ↳ {extra}")
    if ask is not None:
        # 물은 군이 이 명식에서 암장이 아니면 낱말 뜻 줄을 싣는다 — '암재가 뭐야?'에 뜻을 답하되
        # 이 명식의 사실로 옮기지 않도록 '성립하지 않는다'를 줄 안에 적는다.
        held = {f.group for f in facts}
        for group in topics:
            if group in held:
                continue
            name, hanja = AMJANG_NAMES[group]
            spouse_text = partner_line(result, group) if partner_only else None
            texts = spouse_text or " / ".join(
                f"{it['tenGod']}이 숨은 경우 — {it['text']}"
                for it in data["items"] if it["group"] == group
            )
            lines.append(str(data["termMeaning"]).format(
                name=name, hanja=hanja, group=group, texts=texts,
            ))
    if len(lines) == 1:  # 머리말만 남음(관계 영역인데 배우자 줄이 없음)
        return []
    lines.append(str(data["rule"]))
    if ask is not None:
        lines.append(str(data["askedFrame"]))
    return lines


def amjang_display(result: ManseV2Result) -> list[AmjangTenGod]:
    """만세력 화면용 암장 십성 목록 — 블록과 같은 판정·같은 문구.

    Args:
        result: 대상 명식.

    Returns:
        암장 글자마다 1건(표 순서). 시주 미상·해당 없음이면 빈 목록.
    """
    out: list[AmjangTenGod] = []
    shown: set[str] = set()
    for fact in amjang_facts(result):
        extra = None
        if fact.group not in shown:
            shown.add(fact.group)
            extra = partner_line(result, fact.group)
        out.append(AmjangTenGod(
            group=fact.group, name=fact.name, hanja=fact.hanja, stem=fact.stem,
            ten_god=fact.ten_god,
            hosts=[
                AmjangHost(pillar=pos, branch=branch, stage=stage)
                for pos, branch, stage in fact.hosts
            ],
            text=fact.text, partner_text=extra,
        ))
    return out


__all__ = [
    "AMJANG_NAMES", "AmjangAsk", "AmjangFact", "amjang_ask", "amjang_block", "amjang_display",
    "amjang_facts", "group_states", "is_amjang_question", "partner_group", "partner_line",
]
