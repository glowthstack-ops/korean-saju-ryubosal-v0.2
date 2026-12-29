"""EventCandidateV2 → LLM 입력 직렬화 (Phase 7c — 신 필드 풍부화).

구 계약(polarity·signals·evidence_path) 대신 재설계 출력 차원(quality·confidence_level·
temporal_mode·궁성·12운성 단계)을 한글 톤 힌트로 직렬화한다. LLM은 이 사실을 자연어로 설명만
하고 점수·간지·판정을 계산하지 않는다(절대 원칙 1·2). 단정 표현은 금기룰로 별도 차단한다.
"""

from __future__ import annotations

from collections.abc import Iterable

from saju_shared_types.event_engine import EventCandidateV2
from saju_shared_types.event_taxonomy_v2 import (
    CONFIDENCE_KO,
    PALACE_KO,
    PROHIBITIONS,
    QUALITY_KO,
    TEMPORAL_KO,
    event_display_ko,
)

# 사람에게 의미 있는 근거코드 접두어만 노출(내부 룰 id는 LLM 입력에서 변별만).
# specific-before-general: 더 좁은 접두어를 먼저 둬야 reason_codes_ko가 정확히 매칭한다
# (예: PROFILE_public_official_* 는 일반 PROFILE_ 보다 앞).
_REASON_PREFIX_KO: dict[str, str] = {
    # 직업운 결과 길흉(자료 9-3·9-4·9-6·12·13-1) — LLM이 자연어로 풀어 설명해야 할 '내용' 신호.
    # 합격 기류는 '있다'만 표지한다(2026-11-11 데굴님) — 표지가 없으면 '관련 신호 없음'이고 불합격
    # 위험이 아니다. 불합격 패턴 사유(EXAM_FAIL_*)는 엔진이 더 이상 내보내지 않고 라벨도 없다.
    "EXAM_PASS": "합격 기류 있음",
    "CAREER_EXIT": "퇴직·이탈 리스크",
    "CAREER_SPECIAL": "특수직군 길화",
    "JOBCHANGE_PRESSURE": "압박성 이직",
    "JOBCHANGE_OPPORTUNITY": "기회성 이직",
    # P1 합 완화(2026-09-18) — 합거로 묶인 흉신의 완화·합 결과 관에 의한 관운 강화(길흉 채널 전용).
    "制_합거_흉완화": "합거 흉 완화(묶인 흉신 — 제거 아님)",
    "化_관운강화": "관운 강화(합 결과 오행이 관)",
    "制_합거_길신손상": "희용신 합반(원국 길신이 묶여 지원·조절 기능 약화)",
    "格_운파격경향": "운 파격 경향(격의 상신을 흔드나 원국 구응이 있어 완화)",
    "格_운파격": "운 파격(격의 상신 손상 — 원국 구응 없음)",
    "局_기신성국": "기신 성국(불리 오행이 국을 이뤄 기존 불균형 확대)",
    "根_충근_기반손상": "충근(필요한 천간의 뿌리가 충 — 역할은 남아도 유지 기반 약화)",
    "根_충근_흉정리": "충근(불리한 기운의 뿌리가 충으로 정리)",
    "柱_개두_길신억제": "개두(운 천간이 지지의 필요한 작용을 억제)",
    "柱_절각_길신억제": "절각(운 지지가 천간의 필요한 역할을 받쳐 주지 못함)",
    "柱_개두_흉신억제": "개두(운 천간이 불필요한 지지 기운을 억제 — 오히려 정리)",
    "柱_절각_흉신억제": "절각(운 지지가 불리한 천간 작용을 억제 — 오히려 정리)",
    "柱_원국개두절각_표지": "원국 기둥 개두·절각(표지 — 기운 소통이 매끄럽지 않은 기둥)",
    "通_통관부재": "통관 부재(대립하는 두 기운을 중재할 오행이 원국 표면에 없음)",
    "格_운파격_구응손상": "운 파격(구응하던 글자가 운 충·합거로 작동 불가)",
    "格_원국구응묶임": (
        "원국 구응 묶임(원국 천간에서 격의 약점을 막던 글자가 운 천간과 합으로 묶임 — "
        "막혀 있던 약점이 드러나기 쉬운 기간, 길흉 가감 없는 표지)"
    ),
    "格_월지요충발동": (
        "월지 요충 발동(원국 월지와 시지의 떨어진 충이 운에서 같은 글자로 직접 부딪침 — "
        "잠복해 있던 월지 충이 드러나기 쉬운 기간, 길흉 가감 없는 표지)"
    ),
    "格_월지자형풀림": (
        "월지 자형 풀림(원국 월지에 겹친 같은 글자를 운이 합으로 묶음 — "
        "겹친 기운이 풀리기 쉬운 기간, 길흉 가감 없는 표지)"
    ),
    "特_특수격역행": "특수격 역행(종·전왕의 흐름을 거스르는 기운 유입 — 성립 조건 파괴 경향)",
    "特_종살역행_인성_강도대체": (
        "종살에 역행하는 인성 유입으로 불리 강도를 조정(역할은 한신이나 한신 기준값을 대체)"
    ),
    "特_종살역행_인성_합거완화": (
        "종살에 역행하는 인성 천간이 원국과 합거로 묶임 — 역행 경향만 표기(강도 조정 없음)"
    ),
    "PROFILE_public_official": "공직 발령·전보",
    # 충돌 해결 태그(2026-11-08, effect=tag) — 프로필 상태에 맞는 사건 종류 해석 유도(점수 무관).
    "CONFLICT_prefer_relationship_change": "교제·기혼 프로필 — 같은 신호를 지금 관계 흐름으로 읽음",
    "CONFLICT_prefer_career_change": "재직·프리랜서 프로필 — 같은 신호를 이직·직무 변화로 읽음",
    "CONFLICT_prefer_wealth_change": "비사업자 프로필 — 같은 신호를 사업 시작보다 재물 변동으로",
    "CONFLICT_prefer_creative_output": "상대 확인 안 됨 — 출산보다 결과물·프로젝트로 읽음",
    "CONFLICT_prefer_relocation": "일지 활성 + 인성·재성 — 계약보다 이사·이동이 대표",
    "CONFLICT_over_": "같은 신호의 보조 해석(대표 사건에 종속)",
    # 개인 이력(Life Event Inference) — 과거 확인 사건과의 일치·반복(2026-10-22 라벨 등록).
    "PERSONAL_MATCH": "개인 이력 일치(과거 확인 사건과 같은 신호 유형)",
    "PERSONAL_SEED": "개인 이력 반복 시드(사주 신호가 약해도 되풀이된 사건)",
    "PERSONAL_GLYPH_REPEAT": "개인 이력 반복(같은 월운 글자에서 같은 사건이 되풀이됨)",
    # 대운 천간 오행 경계(2026-12-28) — 교운 가중 차등이 붙은 직업 전환 후보.
    "STEM_PHASE_BOUNDARY_SET": (
        "대운 천간 오행 묶음이 바뀌는 큰 경계 무렵(일의 방향을 두고 고민이 많아지기 쉬운 때)"
    ),
    "STEM_PHASE_BOUNDARY_ELEMENT": (
        "대운 천간 오행이 넘어가는 작은 경계 무렵(일의 내용·방식이 달라지기 쉬운 때)"
    ),
    # 인성 동요 신호(2026-08-10, relation_target_ten_god_rules) — 일반 REL_ 보다 앞.
    "REL_CHUNG_RESOURCE_RENEWAL": "문서 교체 자극(기존 계약·문서를 깨고 갈아타는 흐름)",
    "REL_CHUNG_RESOURCE_UNROOTED": "문서 동요(받치는 힘 약함 — 성사보다 흔들림·지연 배경)",
    # 2026-10-15 — 용신 품질군 차등(유익형 가중)·운↔운 충 보조 근거. FLAT 코드는 감사용이라 미등록.
    "YONG_TIER_FAVORABLE": "용신 유익형 가중(유익한 발현 후보 우선)",
    # 2026-10-15 — 세운 육신별 사건 신호(교재 6장 대조).
    "JIECAI_RESTRAINED_BY_OFFICER": "관살이 겁재를 제어(분쟁·손재 완화)",
    "SAME_GOD_HAP": "운 천간이 원국과 합(그 십성 사건 강화)",
    "RESOURCE_WEALTH_HAP_SPECULATION": "인성·재성 합(불로 이득을 바라는 흐름 — 투기 주의)",
    "OFFICER_YEAR_RELOCATION": "관성 해의 장소 변경(사무실 이전 등)",
    "OUTPUT_YEAR_RELATIONSHIP_CHANGE": "식상 해의 인연 교체 흐름",
    "TRANSIT_CLASH": "운끼리 충(변화 보조 근거)",
    "OUTPUT_AUTHORITY_RELOCATION": "식상·관성이 함께 온 운(자리 이동 쪽 후보)",
    "RELOC_COMPANION_YEOKMA": "운 지지가 역마(이동 동반 신호)",
    "RELOC_COMPANION_CLASH": "운 지지가 원국 지지를 충(이동 동반 신호)",
    "RELOC_COMPANION_HAP": "운이 원국과 합(이동 동반 신호)",
    # 2026-10-16 — 역할별 사건 전환 시드(사흉신 용신 운·사길신 기신 운) + 유입 강도·상위 뿌리 코드.
    # 2026-10-25 — 연애운 대조(외부 강의 4편) 실험 코드.
    "LOVE_QISHA_FEMALE_PARTNER": "편관 운(여성 명식 — 이성 인연이 걸리기 쉬운 해·달)",
    "LOVE_QISHA_STRONG_INFLOW": "편관이 천간·동계열로 강하게 유입",
    "LOVE_QISHA_PRESSURE": (
        "원국 관살이 많거나 혼잡 — 인연과 함께 갈등·선택 폭 확대 주의(이별 단정 아님)"
    ),
    "LOVE_PARTNER_ELEMENT_DAEWOON": "배우자성 오행이 약한데 대운이 그 오행을 보강(결혼 배경)",
    # 결혼운 강의 7편(2026-11-07) — 실험 4종 코드 + 합 궁위별 인연 성격(서술 전용).
    "LOVE_PARTNER_HAP_CONFLUENCE": "배우자성 운과 배우자궁(일지) 합이 같은 때 겹침(결혼 신호 합류)",
    "LOVE_FEMALE_OFFICER_RESOURCE": (
        "관성은 있고 인성이 없는 여성 명식에 인성 운 — 관이 인성을 타고 들어오는 '사랑받는' 결"
    ),
    "LOVE_MALE_PEER_BREAKS_WEALTH": (
        "재성이 있는 남성 명식에 비겁 운 — 진행 중인 인연·결혼 조율이 흔들리기 쉬운 때(결렬 단정 "
        "아님)"
    ),
    "LOVE_MONTH_CLASH_ENV_SHIFT": "월지 충 동반 — 직장·환경 변화와 맞물려 인연이 움직일 수 있는 결",
    "REL_HAP_day_pillar": (
        "배우자궁(일지) 합 — 배우자 자리에 직접 닿는 인연(육합=끌림·삼합=가족 확장 결)"
    ),
    "REL_HAP_month_pillar": "월지 합 — 부모 주선·직장·사회 쪽에서 닿는 인연 결",
    "REL_HAP_year_pillar": "연지 합 — 집안·윗세대 쪽에서 닿는 인연 결",
    "REL_HAP_hour_pillar": "시지 합 — 자녀 자리가 먼저 움직이는(아이 먼저) 결도 포함",
    "REL_BOKEUM_day_pillar": "일지 복음(배우자궁과 같은 글자 해) — 결혼·관계 자극 보조",
    "ROLE_SEED_SHANGGUAN_YONG": "상관 용신 운(재능 발휘·표현·발표 쪽 전환)",
    "ROLE_SEED_QISHA_YONG": "편관 용신 운(책임 있는 역할·직책 쪽 전환)",
    "ROLE_SEED_PIANYIN_YONG": "편인 용신 운(자격·전문 연구·산출 쪽 전환)",
    "ROLE_SEED_ZHENGGUAN_GI": "정관 기신 운(조직 구속·부담 속 역할 변동 쪽 전환)",
    "ROLE_SEED_ZHENGYIN_GI": "정인 기신 운(의존·정체·결정 지연 쪽 전환)",
    "ROLE_SEED_SHISHEN_GI": "식신 기신 운(설기 과다 — 소모·과로·지출 쪽 전환)",
    "ROLE_INFLOW_SAME_GOD": "운 간여지동(같은 십성이 천간·지지로 강하게 유입)",
    "ROLE_INFLOW_SAME_GROUP": "같은 십성군 천간·지지 유입",
    "ROLE_INFLOW_STEM": "천간으로만 유입(약한 유입)",
    "ROLE_INFLOW_BRANCH": "지지로만 유입(약한 유입)",
    "ROLE_UPPER_SUPPORT_": "상위 운(대운·세운)에도 같은 십성 뿌리",
    "REL_": "관계 발동",
    "FLOW_GEN": "상생 흐름",
    "FLOW_REVERSE": "역행 흐름",
    "REPEAT_": "반복 강화",
    "MIXED_": "혼합 신호",
    "PROFILE_marriage_to_change": "기혼 프로필 — 결혼 신호를 배우자·가정 관계 이슈로 읽음",
    "PROFILE_job_gain_to_career_change_move": (
        "재직자 프로필 — 취업 신호에 이동운이 함께 들어와 이직(직장 옮김)으로 읽음"
    ),
    "PROFILE_career_change_to_job_gain": "무직 프로필 — 이직 신호를 취업으로 읽음(옮길 직장 없음)",
    "PROFILE_student_job_parttime": (
        "학생 프로필 — 취업 신호는 아르바이트·근로장학·인턴 등 단기 일자리로"
    ),
    "PROFILE_retired_late_career": (
        "은퇴자 프로필 — 재취업·아르바이트·자문까지 폭넓게(늦은 나이 취업도 배제하지 않음)"
    ),
    "PROFILE_married_outside_attraction_caution": (
        "기혼인데 이성 인연 신호가 강한 해 — 배우자 외 인연·유혹이 걸리기 쉬우니 관계 경계·"
        "오해 주의(외도 단정 금지)"
    ),
    "GATE_": "현실 보정",
    "PROFILE_": "프로필 반영",
    # 공망 서브타입(2026-08-21 확정 의미론 — 三命通會 '合則不能空') — 일반 VOID_ 보다 앞.
    # 전실=실체화, 합=차단막 약화·억제되던 대상의 활성화(공망의 흉함 발동이 아님).
    "VOID_FILL": "공망 전실(실체화)",
    "VOID_COMBINE": "공망 해소·접촉(합 — 억제 완화)",
    "VOID_": "공망 지연",
    "YONGGI_": "용기신 품질",
    "SUPPRESS_": "신호 약화",
    "DIFFUSE_": "복수 가능성",
}

# 사용자 본문에 그대로 노출되면 안 되는 내부 분류 라벨(순화 대상 — 근거 경로 누출 방지).
# '상생/역행 흐름'과 직업운 결과 길흉 라벨은 LLM이 그대로 풀어 써야 할 '내용'이라 제외한다
# (나머지는 명백한 내부 용어 — 본문 노출 시 순화 대상).
_CONTENT_LABELS = frozenset({
    "상생 흐름", "역행 흐름",
    "합격 기류 있음", "퇴직·이탈 리스크", "특수직군 길화",
    "압박성 이직", "기회성 이직", "공직 발령·전보",
    # 인성 동요 신호 — LLM이 그대로 풀어 써야 할 '내용'(교체 방향/동요 게이트).
    "문서 교체 자극(기존 계약·문서를 깨고 갈아타는 흐름)",
    "문서 동요(받치는 힘 약함 — 성사보다 흔들림·지연 배경)",
})
#: 접두어 대조 순서 — 긴 접두어부터. 표에 적힌 순서대로 대조하면 `格_운파격` 이
#: `格_운파격_구응손상` 을 가려 구응 손상이 "원국 구응 없음" 라벨로 나갔다(2026-12-08 교정).
#: 길이가 같은 접두어끼리는 서로의 접두어가 될 수 없으므로 표 순서를 그대로 둔다.
_REASON_PREFIXES_LONGEST_FIRST: tuple[str, ...] = tuple(
    sorted(_REASON_PREFIX_KO, key=len, reverse=True)
)
INTERNAL_JARGON_LABELS: tuple[str, ...] = tuple(
    ko
    for ko in dict.fromkeys(_REASON_PREFIX_KO.values())
    if ko not in _CONTENT_LABELS
)

#: 합격 기류 표지 읽는 법(2026-11-11 데굴님) — 시험·합격·취업 질문과 학업 리포트에 함께 싣는다.
#: 2026-12-19(합격운 영상 대조): 준비 전제 문장과 [시험운 주의 신호] 블록의 자리를 더했다 — 불리를
#: 말하는 자리는 그 블록에 실린 해뿐이다(표지 없는 기간 = 관련 신호 없음은 그대로).
EXAM_CURRENT_RULE = (
    "[합격 기류 읽는 법] 후보 줄에 '합격 기류 있음'이 붙은 기간만 합격 기류가 있다고 말할 것. "
    "표지가 없는 기간은 '합격과 관련한 신호가 따로 보이지 않는다'까지만 말하고, 불합격·탈락 "
    "위험이나 나쁜 결과로 말하지 말 것(신호가 없다는 뜻이지 불리하다는 뜻이 아니다). "
    "합격 기류가 있어도 합격을 확정하지 말 것. 승진·인정 후보에 붙은 표지는 '승진 심사를 "
    "통과하는 쪽의 기류'로 옮겨 말하고 승진을 확정하지 말 것. 합격 기류는 준비해 온 사람이 "
    "결과를 내기 좋은 때라는 뜻이다 — 준비 없이 운만으로 붙는다고 말하지 말 것. 시험운이 "
    "불리한 쪽이라는 말은 [시험운 주의 신호] 블록에 실린 해에만 하고, 그 해에도 '더 노력이 "
    "필요하다'로 말할 것."
)
#: 후보 줄에 붙는 합격 기류 표지(사유 라벨 SSOT 와 같은 문자열).
EXAM_CURRENT_LABEL = _REASON_PREFIX_KO["EXAM_PASS"]


def needs_exam_current_rule(text: str) -> bool:
    """본문에 합격 기류 표지가 실렸는데 읽는 법 규칙이 아직 없으면 True.

    표지는 후보 줄을 따라 질문 종류·섹션과 무관하게 실린다(직업운·총운·일 단위 질문, 학업 리포트의
    구조·전망 섹션 등). 규칙을 질문 종류로만 붙이면 표지만 실리는 자리가 생기므로(2026-11-11 점검),
    채팅·리포트가 본문 조립 뒤 이 함수로 한 번 더 확인해 규칙을 붙인다. 규칙 문장 자체가 표지
    문자열을 인용하므로 규칙이 이미 있으면 False 다(중복 방지).
    """
    return EXAM_CURRENT_RULE not in text and EXAM_CURRENT_LABEL in text


def exam_current_note(reason_codes: Iterable[str]) -> str:
    """기간 줄 접미사 — 후보 근거에 합격 기류 사유(`EXAM_PASS_*`)가 있으면 ' · 합격 기류 있음'.

    리포트의 기간 줄(시점 클러스터 후보 줄·월별 흐름·연도별 흐름)에 붙인다(2026-11-11). 종전에는
    리포트에서 표지가 '[내부 근거]' 블록(상위 3건의 사유 사슬, 기간 없음)으로만 실려 어느 기간의
    표지인지 알 수 없었다. 사유가 없으면 빈 문자열 — 줄은 종전 그대로다(표기 전용, 점수·판정 불변).
    """
    if any(str(code).startswith("EXAM_PASS") for code in reason_codes):
        return f" · {EXAM_CURRENT_LABEL}"
    return ""

# event_key → 금기룰 설명(있으면 LLM 입력에 톤 제한으로 부착).
_PROHIBITION_BY_KEY: dict[str, list[str]] = {}
for _rid, _desc, _keys in PROHIBITIONS:
    for _k in _keys:
        _PROHIBITION_BY_KEY.setdefault(_k, []).append(_desc)


def _void_pair_label(code: str) -> str | None:
    """공망 서브타입 코드의 글자 쌍 접미를 라벨에 반영(오지목 방지 — 2026-08-21).

    'VOID_COMBINE_RELEASE:申-巳(시지)' → '공망 해소·접촉(운 申이 공망지 巳(시지)와 합)'.
    쌍이 없으면 None(일반 prefix 라벨 사용).
    """
    if code.startswith("VOID_COMBINE_RELEASE:"):
        pair = code.partition(":")[2]
        luck_b, _, natal_b = pair.partition("-")
        if luck_b and natal_b:
            return f"공망 해소·접촉(운 {luck_b}이 공망지 {natal_b}와 합 — 억제 완화)"
    if code.startswith("VOID_FILL:"):
        branch = code.partition(":")[2]
        if branch:
            return f"공망 전실(실체화 — 공망지 {branch} 채움)"
    if code.startswith("PERSONAL_GLYPH_REPEAT:"):
        # 'PERSONAL_GLYPH_REPEAT:亥:4/11' → 수치만(회사·사례 지목 없음 — 2026-10-22 데굴님 결정).
        _, glyph, ratio = (code.split(":") + ["", ""])[:3]
        if glyph and ratio:
            return (
                f"개인 이력 반복(같은 {glyph}월 글자에서 같은 사건 {ratio}건 — 기대 비율 1/12, "
                "특정 사례·회사 지목 아님)"
            )
    return None


def reason_codes_ko(reason_codes: list[str]) -> list[str]:
    """근거코드 목록 → 사람용 한글 분류(중복 제거, 순서 보존)."""
    out: list[str] = []
    for code in reason_codes:
        pair_label = _void_pair_label(code)
        if pair_label is not None:
            if pair_label not in out:
                out.append(pair_label)
            continue
        for prefix in _REASON_PREFIXES_LONGEST_FIRST:
            if code.startswith(prefix):
                ko = _REASON_PREFIX_KO[prefix]
                if ko not in out:
                    out.append(ko)
                break
    return out


def prohibitions_for(event_key: str) -> list[str]:
    """이벤트 키에 부착된 금기 표현 규칙(없으면 빈 목록)."""
    return list(_PROHIBITION_BY_KEY.get(event_key, []))


def score_band(score: int) -> str:
    """display_score → 거친 신호 강도 밴드(절대 점수 노출 대신 — LIFE_EVENT_INFERENCE §6)."""
    if score >= 75:
        return "강"
    if score >= 50:
        return "중"
    return "약"


def serialize_candidate_v2(c: EventCandidateV2) -> dict[str, object]:
    """후보 1건을 LLM 입력용 한글 톤 힌트 dict로 직렬화한다.

    1차 신호는 사건화 강도(confidence)·길흉(quality)·현실 적합(life_fit)이며, score는 절대값 대신
    거친 밴드(강/중/약)로만 노출한다(표시용 격하 — 절대 점수 신뢰 금지).
    """
    return {
        # 방향 인지 라벨(2026-07-22 P2) — '횡재+손실' 류 모순 차단(판정·점수 불변).
        "event_ko": event_display_ko(
            str(c.event_key), c.quality.value if c.quality else None,
        ),
        "period": c.period,
        "confidence_ko": CONFIDENCE_KO.get(c.confidence_level, ""),
        "quality_ko": QUALITY_KO.get(c.quality, "") if c.quality else "",
        "temporal_ko": TEMPORAL_KO.get(c.temporal_mode, "") if c.temporal_mode else "",
        "palace_ko": PALACE_KO.get(c.palace, "") if c.palace else "",
        "phase": c.event_phase or "",
        "score_band": score_band(c.score),  # 표시용 — 절대 점수 대신 강/중/약
        "personal_pattern": c.personal_match > 0,  # 과거 패턴 일치(있으면 우선 서술 근거)
        "signals_ko": reason_codes_ko(c.reason_codes),
        "prohibitions": prohibitions_for(str(c.event_key)),
    }
