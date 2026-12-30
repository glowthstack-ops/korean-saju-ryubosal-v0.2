"""두 명식 궁합(宮合) 결과 타입 — 관계운 상대(궁합) 모드.

엔진(compatibility_engine)이 원국A↔원국B의 명리 신호(일주 상호작용·십성 관계·용신
상호보완)를 계산해 채운다. LLM은 이 사실을 솔직하게 서술만 한다(CLAUDE.md 1조 — 계산 금지).
방향(보완/마찰/중립) 배정과 전반 톤은 reviewed:false 초안(전문가 감수 전 미보장).
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, Field


class CompatSignalKind(StrEnum):
    """궁합 신호 종류 — 확정 세트(일주 상호작용 / 십성 관계 / 용신 상호보완)."""

    DAY_STEM_COMBINE = "day_stem_combine"      # 일간 천간합
    DAY_BRANCH_SIX = "day_branch_six"          # 일지 육합
    DAY_BRANCH_CLASH = "day_branch_clash"      # 일지 충
    DAY_BRANCH_PUNISH = "day_branch_punish"    # 일지 형
    DAY_BRANCH_BREAK = "day_branch_break"      # 일지 파
    DAY_BRANCH_HARM = "day_branch_harm"        # 일지 해
    DAY_BRANCH_DUPLICATE = "day_branch_dup"    # 일지 복음(같은 글자)
    DAY_PILLAR_SAME = "day_pillar_same"        # 일주 전체 동일(천간·지지) — 동질감·급소(2026-11-07)
    TEN_GOD_TO_PARTNER = "ten_god_to_partner"  # 본인 일간 기준 상대 일간의 십성
    TEN_GOD_TO_SELF = "ten_god_to_self"        # 상대 일간 기준 본인 일간의 십성
    TEN_GOD_COMPLEMENT = "ten_god_complement"  # 내게 약한 십성군을 상대가 채워줌(보완 끌림)
    YONGSIN_SUPPORT = "yongsin_support"        # 상대 오행이 본인 용·희신 보완
    ELEMENT_COMPLEMENT = "element_complement"  # 내게 결핍된 오행을 상대가 강하게 가짐(2026-10-15)
    # 여름생↔겨울생 조후 보완 / 같은 극계절 쏠림(보조) / 가을생×봄·여름생, 봄생×여름생(한 방향)
    SEASON_COMPLEMENT = "season_complement"
    # 신약한 쪽에게 상대 일간이 인성(나를 생함)일 때 — 기운을 받쳐 주는 결(2026-10-27, 끌림 가중 1).
    WEAK_RESOURCE_PARTNER = "weak_resource_partner"
    # 상대 일간의 식상 오행이 내 용·희신일 때 — 상대가 내어놓는 기운이 나를 채움
    # (2026-10-27, 끌림 가중 1).
    OUTPUT_YONGSIN_SUPPORT = "output_yongsin_support"
    YONGSIN_BURDEN = "yongsin_burden"          # 상대 오행이 본인 기·구신 강화
    # 일간 오행 관계(2026-11-18 데굴님 제공): 내가 생해 주는 오행의 사람 / 나를 극하는 오행의 사람.
    ELEMENT_AFFINITY_GOOD = "element_affinity_good"    # 함께하면 좋은 사람(보완)
    ELEMENT_AFFINITY_DRAIN = "element_affinity_drain"  # 함께할 때 운이 깎일 수 있는 사람(마찰)
    PEER_EXCESS = "peer_excess"                # 한쪽 비겁 과다 — 자기 우선 가능성(보조·중립)
    # 남성 명식에 군겁쟁재(구조 패턴 엔진 판정)가 성립 — 재성(남성에게 배우자·돈)을 비겁이 다투는
    # 구조라는 주의 표지(2026-12-30, 데굴님 "궁합은 표지로만"). 보조·중립 — 카운트·톤·끌림 미반영.
    CONTESTED_WEALTH_MALE = "contested_wealth_male"
    SINSAL_CHARM = "sinsal_charm"              # 홍염 교차 끌림(보조 — 가볍게)
    # 개인 도화(진도화 성립) — 그 사람이 매력적으로 비치기 쉬운 결(보조). 두 사람의 상호 끌림
    # 판정이 아니므로 끌림 점수에 넣지 않는다(2026-10-13 도화 정비).
    SINSAL_DOHWA = "sinsal_dohwa"
    SINSAL_FRICTION = "sinsal_friction"        # 원진·귀문 거슬림(보조 — 가볍게)


class CompatDirection(StrEnum):
    """신호가 관계에 작용하는 방향(reviewed:false 배정)."""

    HARMONY = "보완"
    FRICTION = "마찰"
    NEUTRAL = "중립"


class CompatSignal(BaseModel):
    """궁합 신호 1개 — 엔진 계산 사실 + 방향 태그."""

    kind: CompatSignalKind
    label: str  # 한글 신호명(예: '일지 육합')
    detail: str  # 글자 단위 설명(예: '본인 일지 亥 ↔ 상대 일지 寅 육합(化木)')
    direction: CompatDirection
    # 보조 신호(신살 교차 등) — 보완/마찰 카운트·전반 톤에 반영하지 않고 가볍게만 언급.
    auxiliary: bool = False


class CompatibilityReport(BaseModel):
    """두 명식 궁합 분석 결과(원국A↔원국B). 관계운 RP-04·RP-05·RP-08 입력."""

    self_label: str
    partner_label: str
    self_day: str  # 본인 일주 간지(예: '己亥')
    partner_day: str  # 상대 일주 간지
    signals: list[CompatSignal] = Field(default_factory=list)
    harmony_count: int = 0
    friction_count: int = 0
    summary: str = ""  # 전반 톤(보완/마찰 카운트 기반 — reviewed:false 휴리스틱)
    # 끌림(자극) 채널 — 안정(보완/마찰)과 분리. 충·형·도화·홍염·천간합 등 '스파크/매력'의 세기.
    # 궁합 자료: "충·살이 많아도 확 끌릴 수 있다" — 끌림(activation) ≠ 좋은 궁합(안정). 강/중/약.
    attraction_score: int = 0
    attraction_band: str = ""  # 강/중/약 — 빈 문자열이면 미산정
