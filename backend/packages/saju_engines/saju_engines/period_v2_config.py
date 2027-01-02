"""총운 경로 V2 설정 — 플래그·버전 태그·운주 가중 (2026-07-27 데굴님 확정).

적용 범위(승인): **총운 경로 전체**(일운·월 총운·연 총운 + 토픽 M15)와 그 경로의
계층형 grounding·도메인 슬롯 점수. 사건 후보 생성·순위, 결혼/이직/재물 이벤트 엔진,
리포트, 기존 사전계산 결과, 다른 intent의 점수 체계는 **미적용**이다.

플래그 규약: 기존 beta 관례(`.env.beta`, import 시점 상수)를 따른다. 기본값은 전부
False라 파일이 없으면 기존 출력이 byte 단위로 보존되고 pytest의 OFF 기준 회귀가
오염되지 않는다. 운영 적용은 `.env.beta`에 값을 넣고 재기동한다(무중단 토글 아님).

생성 파이프라인(2026-07-27 데굴님 확정 — 재생성 철회): **LLM은 요청당 1회만 호출한다.**
엔진 사실은 canonical claim으로 미리 제공하고, 생성 후 의미 역전은 해당 문장만
결정론적으로 교체한다. 전체 구조가 불완전하면 추가 LLM 호출 대신 서버 템플릿으로
조립한다. 유료 Q&A 서비스에서 재생성을 기본 안전장치로 두면 사용자 비용과 서버 원가를
동시에 늘리는데, 이 문제는 창작이 아니라 엔진 확정값 반영으로 풀리는 문제다.
"""

from __future__ import annotations

import logging
import os


class ConfigurationError(RuntimeError):
    """플래그 조합이 무효일 때 기동을 차단하는 예외."""


def _env_flag(name: str) -> bool:
    """환경변수 → bool(미설정은 False)."""
    return os.environ.get(name, "false").strip().lower() in ("1", "true", "yes")


# ── 플래그 ────────────────────────────────────────────────────────────────
# P0 관계 의미 패치 — canonical claim 제공 + 생성 후 역전 문장의 결정론적 교체.
# 운영에서는 사실상 항상 켠다. 끄면 엔진 모순이 그대로 사용자에게 노출된다.
RELATION_SEMANTIC_PATCH_ENABLED: bool = _env_flag("SAJU_RELATION_SEMANTIC_PATCH_ENABLED")
# P1·P2 계층형 grounding — 상위 운 결합·층간 충·연월일 역할 요약.
PERIOD_HIERARCHY_ENABLED: bool = _env_flag("SAJU_PERIOD_HIERARCHY_ENABLED")
# P3 신호 polarity V2 — 부호를 운주 라벨이 아니라 관계 결과에서 도출.
PILLAR_POLARITY_V2_ENABLED: bool = _env_flag("SAJU_PILLAR_POLARITY_V2_ENABLED")
# 부정 방향 국소 캡(P0.5b) — 같은 카테고리에서 대운·세운의 부정 지지가 없으면
# 월·일운 부정만으로 '불리 우세'에 진입하지 못하게 한다. 판정 로직은 검증을 마쳤고
# 남은 검증 대상은 LLM 표현 계약이라, 플래그로 분리해 문장 확인 후 켠다.
LOCAL_ADVERSE_ONLY_ENABLED: bool = _env_flag("SAJU_LOCAL_ADVERSE_ONLY_ENABLED")
# 패치로도 복구가 안 될 때 엔진 데이터만으로 조립한 안전 템플릿을 쓴다(추가 LLM 호출 없음).
SAFE_TEMPLATE_FALLBACK_ENABLED: bool = _env_flag("SAJU_SAFE_TEMPLATE_FALLBACK_ENABLED")
# P2 사건 범위 게이트 — minor-only 후보의 주요 사건 Top-N 제외 + 후보별 층위 grounding 노출.
# P2-1에서 candidate_source_layers를 채우면 grounding이 곧바로 살아나 프롬프트가 바뀌므로,
# "산출"과 "노출"을 이 플래그로 분리한다(P2-1은 동작 불변이어야 한다).
EVENT_LOCAL_TRIGGER_GATE_ENABLED: bool = _env_flag("SAJU_EVENT_LOCAL_TRIGGER_GATE_ENABLED")
# P2-3b dual-run — 같은 요청·같은 후보 집합을 reducer 직전에서 legacy·scoped 두 번
# 선택해 후보 ID로 비교한다. **사용자에게는 legacy 결과만 반환**하며 scoped는 감사
# 전용이다. 계측 비용(선별 1회 추가)이 있어 기본 OFF이고 측정 환경에서만 켠다.
EVENT_PROCESS_DUAL_RUN_ENABLED: bool = _env_flag("SAJU_EVENT_PROCESS_DUAL_RUN_ENABLED")
# P0 월 커버리지 감사(2026-09-18 데굴님 지시, 전문가 반박 사례) — 기반 최고 달 누락·
# 비후보 달 결정 권고를 LLM 재호출 없이 엔진 확정 문장 삽입으로 보정한다. 점수·판정 불변.
MONTH_COVERAGE_AUDIT_ENABLED: bool = _env_flag("SAJU_MONTH_COVERAGE_AUDIT_ENABLED")
# P1 합 완화(2026-09-18 데굴님 지시 — 전문가 취지 "기신 억제 + 관운 강화", "지병 완화") —
# 운 흉신 글자가 합거로 묶이면 결과 유불리(favorability)를 한 단계 완화하고, 합 결과 오행이
# 관이면 관 계열 사건에 관운 강화 보정을 더한다. 점수·순위·사건 종류 불변. 월 등급 쪽은
# saju_manse_analysis.luck.luck_cycles가 같은 환경변수를 따로 읽는다(패키지 의존 방향).
HAP_MITIGATION_ENABLED: bool = _env_flag("SAJU_HAP_MITIGATION_ENABLED")
# C6 B/C 세운-대운 맥락 실험(2026-10-08 데굴님 승인) — LuckPillar.daewoon_context_score 별도
# 필드만 채운다. luck_score·라벨·기존 소비자 불변. 계산은 saju_manse_analysis.luck.luck_cycles 가
# 같은 환경변수를 따로 읽는다.
SEWOON_DAEWOON_CONTEXT_ENABLED: bool = _env_flag("SAJU_SEWOON_DAEWOON_CONTEXT_ENABLED")
# 운 기둥 지지 중기·여기 십성 신호(2026-10-08 데굴님 승인, shadow) — 채점 대상 기둥에만 중기
# 0.9×0.6·여기 0.9×0.35(원국 통근 ROOT_HIDDEN_WEIGHT 비율 재사용), 같은 십성군은 max(중복 가산
# 없음). **실험용 채택 규칙**(고전 수치 아님).
TRANSIT_HIDDEN_STEM_ENABLED: bool = _env_flag("SAJU_TRANSIT_HIDDEN_STEM_ENABLED")
# 관할 상위 운을 절기 기준으로 고른다(2026-11-11 데굴님 승인 — 합격운 글 점검 중 발견). 세운은
# 입춘에, 월운은 절(節)에 바뀌는데 종전에는 라벨의 양력 연·월로 골랐다. 두 갈래를 따로 켠다
# (측정 `scripts/measure_jeolgi_parent_luck.py` — 기본 OFF, 기존 출력 보존).
# - MONTH: 일운의 관할 월운을 절기월로 — 절입 전 초순 날에 다음 절기월의 월운이 붙던 것, 기준 연도
#   12달 밖 절기월(1월 등)의 날에 월운 층이 없던 것. 사건 엔진 스택·택일 월 적합. 사전계산은 이미
#   절기월을 쓴다(`_seolgi_month_labels`).
# - YEAR: 丑월(라벨 'YYYY-01')과 입춘 전 날의 관할 세운을 전년으로. 사건 엔진 스택·사전계산 상위 운·
#   건강 창 월 배경·반복 구조 위층·충 완화 연도 보탬·택일 연 흐름. 실사례(丑월 입사 2건)에서는
#   종전 쪽이 표지를 더 잡아 보류 — 동지·양력 세수 관점과 맞닿는 논점이라 표본이 더 필요하다.
JEOLGI_PARENT_MONTH_ENABLED: bool = _env_flag("SAJU_JEOLGI_PARENT_MONTH_ENABLED")
JEOLGI_PARENT_YEAR_ENABLED: bool = _env_flag("SAJU_JEOLGI_PARENT_YEAR_ENABLED")
# CALIBRATE: 관운 강화 favorability 가산(데굴님 승인 제안값, shadow 실측 후 조정).
HAP_OFFICER_BOOST: float = 0.3
# 관계 용어 층위 정리 v2(2026-09-18 데굴님 승인, 전문가 참고 기준) — 서술·표기 전용, 점수·판정 불변:
# 구조 패턴 4단 서술(작용→영역→양상→성립 조건), 쟁합의 십성 라벨, 합처봉충 표기, 세운병림 표지.
RELATION_TERMS_V2_ENABLED: bool = _env_flag("SAJU_RELATION_TERMS_V2_ENABLED")
# CALIBRATE: 용희신 합거 손상(길신 묶임) favorability 감점·월 등급 감점(HAP_MITIGATION 플래그 공유).
HAP_HARM_PENALTY: float = 0.3
# CALIBRATE(2026-09-18 데굴님 승인, HAP_MITIGATION 플래그 공유 — 배경 감점, favorability만):
# 運破格(운 십성이 격의 상신을 손상 + 원국 구응 없음)·기신 성국(운 지지로 완성된 국의 오행이
# 기·구신).
GEOK_BREAK_PENALTY: float = 0.2
GISIN_LOCAL_PENALTY: float = 0.2
# CALIBRATE(2026-10-08 데굴님 결정 — 종살 인성 운 감점 방식 정리): 종살격(override) 명식에 인성
# 천간이 운으로 들어오면(특수격 역행 성립) 한신 기준값(−0.3)에 −GEOK_BREAK_PENALTY 를 얹는 대신
# 기준값을 이 값으로 **대체**한다(이전 합산 −0.5 를 하나의 기준값으로 통합, −0.7 상향은 사례 검증 후
# 별도 결정). 운 천간이 원국과 합거로 묶이면 대체·감점 모두 적용하지 않는다. 지지 인성·가종·다른
# 종격은 범위 밖(기존 특수격 역행 −GEOK_BREAK_PENALTY 유지).
JONGSAL_RESOURCE_BREACH_FAV: float = -0.5
# 사건 어휘 층(2026-09-18 데굴님 승인, 전문가 참고 기준 B1·B2·B6) — 서술·표기·감사 전용, 점수 불변:
# 후보별 '공통 사건 유형' 결정론 분류, 사건 서술 계약(경쟁≠탈락≠손실·기회≠성취≠유지·체감→관찰 가능
# 사건 번역·발생→진행→결과→후속), 손실 확정어 감사.
EVENT_LEXICON_ENABLED: bool = _env_flag("SAJU_EVENT_LEXICON_ENABLED")
# 구조 배경 보강(A2, 2026-09-18 승인) — 충근·개두절각·통관 부재·구응 손상·특수격 역행. 판정 층.
STRUCTURE_BACKGROUND_ENABLED: bool = _env_flag("SAJU_STRUCTURE_BACKGROUND_ENABLED")
# CALIBRATE(A2): 충근(용·희신 유일 뿌리 충) 감점 / 개두·절각(운 기둥)·통관 부재 감점.
STRUCTURE_ROOT_PENALTY: float = 0.2
STRUCTURE_PILLAR_PENALTY: float = 0.1
# 기회·호전 사전(P1, 2026-09-18 승인) — 위험 사전의 긍정 대칭 층. 경량 엔진 판정을 후보 서술에
# '호전·기회 신호' 줄로 노출한다. 점수·순위 불변, 성사 확정 금지. 기본 OFF.
OPPORTUNITY_ENABLED: bool = _env_flag("SAJU_OPPORTUNITY_ENABLED")
OPPORTUNITY_MIN_SCORE: float = 0.5  # CALIBRATE: 노출 문턱(base + 트리거 합 − 감쇠)
# 위험 family 보조 증폭 층(P2, 2026-09-18 데굴님 결정) — 위험 사전 항목을 편집하지 않고, 흉 극성과
# 동반된 신살·구조·합 배경을 family 단위 AMPLIFIER 근거 + aux_bonus(상한 risk_scoring의
# _AUX_MAX_BONUS)로 덧붙인다. 후보 생성·적격성·원인 수·persistence 불변(rankable 우선도만
# 소폭 보정). 기본 OFF.
RISK_AUX_AMPLIFIER_ENABLED: bool = _env_flag("SAJU_RISK_AUX_AMPLIFIER_ENABLED")
# 2026-11-12 신살 전수 점검에서 판정을 되살린 이름(자리별 12신살 9종 + 세운·월운 상문·조객)을
# 보조 증폭 조건에 넣을지. 사전은 이 이름들을 처음부터 조건으로 들고 있었으나 판정이 없어 한 번도
# 성립하지 않았다. 켜면 위험 후보의 약 10.6%에 aux 근거가 새로 붙는다(60명식×2년 월운 51,705건
# 측정: aux_bonus 평균 +0.037·최대 +0.066, 하락 0건). 위험 점수 변화라 기본 OFF — 판정·표시는
# 플래그와 무관하게 나간다.
RISK_AUX_REVIVED_SINSAL_ENABLED: bool = _env_flag("SAJU_RISK_AUX_REVIVED_SINSAL_ENABLED")
# C5-1(2026-10-07 데굴님 승인): 연 단위 health_attention 후보를 건강 창 점수
# (health_vulnerability)에서 파생해 기존 health.json 규칙 후보를 치환. OFF 면 기존 동작.
HEALTH_WINDOW_CHANNEL_ENABLED: bool = _env_flag("SAJU_HEALTH_WINDOW_CHANNEL_ENABLED")
# 비겁 용신 × 비겁 운 유입 → 직장·역할 이동(career_change) 시드(2026-10-14 데굴님 확정 규칙).
# 기본 ON — 실사례(2026-10 戊戌월 권고사직) 기반 규칙이라 미설정은 켠 것으로 본다. 'false'로만 끈다.
PEER_YONGSIN_MOBILITY_ENABLED: bool = (
    os.environ.get("SAJU_PEER_YONGSIN_MOBILITY_ENABLED", "true").strip().lower()
    in ("1", "true", "yes")
)
# 비겁 기신 × 비겁 운 유입 → 직장·역할 이동(불익) 시드 — 용신 시드의 대칭(2026-10-15 데굴님 확정,
# 기본 ON).
PEER_GISIN_MOBILITY_ENABLED: bool = (
    os.environ.get("SAJU_PEER_GISIN_MOBILITY_ENABLED", "true").strip().lower()
    in ("1", "true", "yes")
)
# 개인 글자 지문의 점수 반영(직장 이력 캘리브레이션 P1, 2026-10-22). 기본 OFF — 글자 차원은
# 근거 코드·서술에만 쓰고, 점수 가중은 leave-one-out 적중 측정이 기준선을 넘을 때만 켠다
# (EMPLOYMENT_HISTORY_CALIBRATION.md §3-3). 'true'로만 켠다.
PERSONAL_GLYPH_SCORE_ENABLED: bool = (
    os.environ.get("SAJU_PERSONAL_GLYPH_SCORE_ENABLED", "false").strip().lower()
    in ("1", "true", "yes")
)
# 이중 충 표지(2026-10-15, 교재 2장·기타절) — favorability 만, 기본 ON(점수 불변이라 적중 영향
# 없음).
DOUBLE_CLASH_FLAG_ENABLED: bool = (
    os.environ.get("SAJU_DOUBLE_CLASH_FLAG_ENABLED", "true").strip().lower() in ("1", "true", "yes")
)
# 같은 영역 다른 사건 후보(2026-10-27 데굴님 "일정 점수가 넘는 모든 사건을 표시") — 질문 사건 키가
# 하나여도 같은 영역(관계=새 인연·관계 변화·결혼 신호·출산 등)의 70점 이상 사건을 별도 블록으로
# 싣는다. 질문 사건 후보·판정은 그대로. 점수 불변 — 'false'면 블록 미노출.
DOMAIN_FAMILY_SCOPE_ENABLED: bool = (
    os.environ.get("SAJU_DOMAIN_FAMILY_SCOPE_ENABLED", "true").strip().lower()
    in ("1", "true", "yes")
)
# 관계 적중 중복 제거(2026-10-27) — 원국에 같은 글자가 둘 이상이면 만세력 엔진이 관계 문자열을
# 자리마다 한 번씩 내고(`충:巳-亥` ×2), 해석기는 문자열마다 그 글자의 모든 원국 자리를 붙여 발동이
# N×N 로 불어났다(천간합·해 등 점수 부풀림). 'true'면 같은 문자열을 한 번만 해석한다(자리는
# natal_refs 가 이미 전부 담는다). 측정(2026-10-27, 동일 셸): 사례집 85사례 지표 전부 불변, 입퇴사
# 이력 운영 기준 trigger95 정밀도 6.3%→6.5%(표지 111→107달·적중 7 유지), trigger70 적중 15→14 —
# 운영 지표가 나빠지지 않아 기본 ON. 'false'로 되돌릴 수 있다.
RELATION_HIT_DEDUP_ENABLED: bool = (
    os.environ.get("SAJU_RELATION_HIT_DEDUP_ENABLED", "true").strip().lower()
    in ("1", "true", "yes")
)
# 같은 기간 다른 영역 강신호(2026-10-27) — 질문 영역 밖 후보 중 '가능성이 높습니다'(70) 이상을
# 짧은 줄로 함께 싣는다(주 서사 승격 금지). 'false'면 미노출.
PERIOD_OTHER_SIGNALS_ENABLED: bool = (
    os.environ.get("SAJU_PERIOD_OTHER_SIGNALS_ENABLED", "true").strip().lower()
    in ("1", "true", "yes")
)
# 원국 구조 × 운에서 온 글자 블록(2026-11-18 데굴님 "원국의 구조는 이러한데 운에서 이런 십성들이
# 옴으로 인해서 이런식의 결과가 나타난다 같은 식") — 채팅 말미·테마 리포트 강의 블록에 원국 한 줄 +
# 대운·세운·월운 층 줄(글자 역할·원국 대비 위치·구조 변화)을 싣는다. 서술 전용(점수·판정 불변),
# 기본 ON(문구·기능층은 노출해야 감수 가능). 'false'면 미노출.
NATAL_LUCK_ROLE_BLOCK_ENABLED: bool = (
    os.environ.get("SAJU_NATAL_LUCK_ROLE_BLOCK_ENABLED", "true").strip().lower()
    in ("1", "true", "yes")
)
# 축 글자 도래 층(2026-11-20 데굴님 "제안대로 진행해. 그리고 비슷한 형태의 풀이로 다른 intent 에
# 대한 풀이를 고도화할 수 있는지를 검토해서 추가 진행") — 질문 주제의 중심 십성군(시험·취업·승진·
# 공모 = 관성·인성, 창업·사업 = 재성·식상, 재물 = 재성 천간/지지 양상)이 원국에 어떻게 놓였고 운의
# 어느 층·자리로 오는지를 주제의 말로 싣는다. 서술 전용(점수·판정 불변), 기본 ON(문구·기능층은
# 노출해야 감수 가능). 'false'면 미노출.
AXIS_LENS_BLOCK_ENABLED: bool = (
    os.environ.get("SAJU_AXIS_LENS_BLOCK_ENABLED", "true").strip().lower()
    in ("1", "true", "yes")
)
# 십성 × 오행 풀이 층(2026-12-24 데굴님 "모두 제안대로 진행해" — 십성×오행 정리 글 대조) — 같은
# 십성도 어느 오행으로 서 있느냐에 따라 일하는 방식이 다르다는 점을 세 자리에 싣는다: ①질문 주제의
# 십성군과 질문 기간의 운(대운·세운)에서 온 십성군의 '일하는 방식' 블록(채팅 말미·리포트 섹션)
# ②원국 관계 줄의 두 글자 관계에 십성·오행 구절("亥 정재(水) ↔ 巳 정인(火): … 사이") ③원국 천간충
# 표기(코어가 내보내지 않던 것을 표기 전용 어댑터로). 구조 배합의 사슬 표기(`chart_note`)는 감지
# 결과의 계산값이라 이 플래그와 무관하게 붙는다. 서술 전용(점수·판정 불변), 기본 ON(문구·기능층은
# 노출해야 감수 가능). 'false'면 세 자리 모두 종전 그대로.
# ④운 천간 역할 줄(같은 날 데굴님 "당연히 오늘의 운세 로직에도 반영해야지" — 일간 10 × 운 천간 10,
# `luck_stem_role.json`): 오늘의 운세 올해·이번 달 패널의 요약 칸, 채팅·리포트 단식 인용 문단,
# 오행 결 블록의 '그 천간이 오는 모양' 구절. 같은 플래그로 끈다.
TEN_GOD_ELEMENT_LAYER_ENABLED: bool = (
    os.environ.get("SAJU_TEN_GOD_ELEMENT_LAYER_ENABLED", "true").strip().lower()
    in ("1", "true", "yes")
)
# 십성 자리 층(2026-12-25 데굴님 "그래 제안대로 진행할께" — '천간·지지에 있으면 좋은/안 좋은
# 십성' 글 대조) — 같은 십성도 천간에 있으면 겉으로 드러나는 모습으로, 지지에 있으면 안에서
# 작동하는 모습으로 나타난다는 점을 원국 글자에 붙여 싣는다(8칸: 천간 정관·상관·겁재·재성 / 지지
# 재성·정인·상관·관성).
# 채팅은 질문 주제의 십성군 줄만(재물 = 재성, 직업 = 관성·식상, 학업 = 인성), 성향을 묻는 질문은
# 해당 줄 전부. 리포트는 성향 섹션(W-02·J-02·C-02)과 총운 F-06c. 원문의 '좋은/안 좋은' 표지는 싣지
# 않는다(길흉은 용신·기신 역할이 정한다). 서술 전용(점수·판정 불변), 기본 ON(문구·기능층은 노출해야
# 감수 가능). 'false'면 줄이 붙지 않아 종전 프롬프트와 같다.
TEN_GOD_POSITION_LAYER_ENABLED: bool = (
    os.environ.get("SAJU_TEN_GOD_POSITION_LAYER_ENABLED", "true").strip().lower()
    in ("1", "true", "yes")
)
# 암장 십성 층(2026-12-29 데굴님 결정 "좁게 잡아" · "숨겨진 애인, 비밀 연애라고 직접 서술" —
# doc/v2_2/EXTERNAL_TEXT_GAP_AMJANG_TEN_GOD.md) — 십성군이 원국 천간(일간 제외)·지지 본기에 없고
# 지장간 중기·여기에만 있을 때 암재·암관·암인·암식·암비로 부르고 원국에서의 뜻을 싣는다(판정은
# 지장간 잠복 십성 발현 층과 같은 함수). 채팅은 질문 주제의 십성군 줄만(재물 = 재성, 직업 = 관성·
# 식상, 학업 = 인성, 관계 = 성별의 배우자성), 성향 질문과 암장 십성을 물은 질문은 해당 줄 전부.
# 리포트는 성향 섹션(W-02·J-02·C-02)·총운 F-06c·관계 성향 섹션(R-03·F-06b). 서술 전용(점수·판정
# 불변), 기본 ON(문구·기능층은 노출해야 감수 가능). 'false'면 줄이 붙지 않아 종전 프롬프트와 같다.
AMJANG_TEN_GOD_LAYER_ENABLED: bool = (
    os.environ.get("SAJU_AMJANG_TEN_GOD_LAYER_ENABLED", "true").strip().lower()
    in ("1", "true", "yes")
)
# 글자 물상 층(2026-12-29 데굴님 "천간 글자 쌍 물상부터 진행해, 지지 본기까지 봐야해" —
# doc/v2_2/STRUCTURE_TERMS_AUDIT_2026-12-29.md) — 일간이 원국의 다른 글자(연·월·시 천간, 네 지지의
# 본기)와 만나 이루는 그림의 이름 100칸(기토탁임·독산고목 등)을 엔진이 판정해 싣는다. 채팅은 질문
# 주제의 십성 칸만(암장 십성 층과 같은 주제 표), 성향 질문과 글자 물상을 물은 질문은 전체 칸.
# 리포트는 암장 십성 줄이 붙는 성향 섹션. 운에서 드는 칸·원국 칸의 묶임은 기간 질문의 운 구조
# 블록에 층별로 싣는다. 서술 전용(점수·판정 불변), 기본 ON. 'false'면 줄이 붙지 않는다.
STEM_PAIR_IMAGE_LAYER_ENABLED: bool = (
    os.environ.get("SAJU_STEM_PAIR_IMAGE_LAYER_ENABLED", "true").strip().lower()
    in ("1", "true", "yes")
)
# 대운이 원국과 이루는 충·형 배경 블록(2026-12-29 운 풀이 위계 의견 대조 —
# doc/v2_2/EXTERNAL_TEXT_GAP_LUCK_LAYER_ROLES_20261229.md, 데굴님 "보완 2건 제안대로 진행해") — 기간
# 블록은 연·월·일 층의 관계만 모아, 대운 글자가 원국 글자와만 이루는 충·형·삼형 완성이 프롬프트에
# 실리지 않았다. 사전계산과 같은 탐지기로 그 관계를 골라 '그 대운 10년의 배경' 줄로 싣는다(채팅
# 기간 질문의 구조 블록·리포트 기간 섹션·대운별 페이지). 서술 전용(점수·분야별 상태 불변), 기본 ON.
DAEWOON_NATAL_RELATION_BLOCK_ENABLED: bool = (
    os.environ.get("SAJU_DAEWOON_NATAL_RELATION_BLOCK_ENABLED", "true").strip().lower()
    in ("1", "true", "yes")
)
# 위 층 운과 아래 층 운 사이의 천간 극 블록(2026-12-29 문헌 정리 —
# doc/v2_2/LUCK_LAYER_LITERATURE_20261229.md §3-2, 데굴님 "2번의 보류 2건도 바로 진행해야 할 것
# 같은데?") — 대운과 세운, 세운·대운과 월운의 천간이 서로 극하는 관계(滴天髓 「歲運」의 戰)를 골라
# 극을 받는 글자의 역할(용·희신 / 기·구신)로 방향 문장을 붙인다. 대운과 세운의 간지가 같은 해,
# 천간 극과 지지 충이 함께 든 해도 같은 줄에 적는다. '원국 구조 × 운' 블록과 같은 자리(채팅 기간
# 질문의 구조 블록·리포트 기간 섹션·대운별 페이지). 서술 전용(점수·사건 선별·운 품질 판정 불변),
# 기본 ON. 'false'면 블록이 붙지 않는다.
LUCK_LAYER_STEM_CONTROL_BLOCK_ENABLED: bool = (
    os.environ.get("SAJU_LUCK_LAYER_STEM_CONTROL_BLOCK_ENABLED", "true").strip().lower()
    in ("1", "true", "yes")
)
# 원국 관계의 거리 표기(2026-12-29 인접 점검 2단계 — doc/v2_2/ADJACENCY_AUDIT_2026-12-29.md,
# 데굴님 "1~3단계 제안대로 진행") — 원국 관계 줄에서 두 글자가 붙어 있지 않은 관계에
# '[한 칸 건넘]'·'[멀리 떨어짐]'을 붙이고, 그 표기가 실린 프롬프트에 읽는 법 한 줄을 더한다
# (떨어진 충 = 흔들려 움직이는 정도, 떨어진 합 = 묶는 힘이 느슨함). 표기 전용(성립 판정·점수·
# 안정도 불변), 기본 ON. 'false'면 표기와 규칙 줄이 붙지 않는다. 만세력 화면의 거리 표기는
# 계산 결과(`StructuralInteraction.gap`)를 그대로 보여 주므로 이 플래그와 무관하다.
RELATION_GAP_MARK_ENABLED: bool = (
    os.environ.get("SAJU_RELATION_GAP_MARK_ENABLED", "true").strip().lower()
    in ("1", "true", "yes")
)
# 십성 구조의 자리 표기(2026-12-29 인접 점검 3단계) — 생극·제어 구조(식신생재·관인상생·식신제살
# 등)를 이루는 두 십성 글자가 원국 어느 자리에 놓였는지(붙어 있음 / 한 칸 건너 / 천간과 지지로
# 갈림 / 멀리)를 감지 결과에 싣고 [구조 패턴] 줄 끝에 '[자리: …]'로 붙인다. 성립 조건은 그대로다
# (문헌상 거리는 성립 조건이 아니라 작용 여부·격의 높낮이를 가른다 — 子平眞詮·滴天髓 通關 原注).
# 서술 전용(성립·강도·점수 불변), 기본 ON. 'false'면 자리 표기가 붙지 않는다.
STRUCTURE_LEG_POSITION_NOTE_ENABLED: bool = (
    os.environ.get("SAJU_STRUCTURE_LEG_POSITION_NOTE_ENABLED", "true").strip().lower()
    in ("1", "true", "yes")
)
# 원국 천간의 뿌리 표기(2026-12-31 — doc/v2_2/EXTERNAL_TEXT_GAP_STUDY_NOTES_79_83_20261231.md) —
# 연간·월간·시간이 지지 지장간에 같은 오행을 두는지(깊은 뿌리 / 얕은 뿌리 / 없음)와 그 뿌리의
# 충·공망을 명식 머리말에 한 줄로 싣고 읽는 법을 붙인다. 기준은 일간 통근과 같다(지장간 전체·같은
# 오행). 서술 전용(점수·용신·격국·사건 후보 불변), 기본 ON. 'false'면 두 줄이 붙지 않는다.
STEM_ROOT_NOTE_ENABLED: bool = (
    os.environ.get("SAJU_STEM_ROOT_NOTE_ENABLED", "true").strip().lower()
    in ("1", "true", "yes")
)
# 이직과 보수 층(2026-12-31 "이직할수록 연봉이 오르는 사주" 글 대조 —
# doc/v2_2/EXTERNAL_TEXT_GAP_JOB_MOVE_PAY_20261231.md, 데굴님 "그래, 제안대로 진행해") — ①이동지
# (寅申巳亥) 줄에 글자의 역할을 함께 적고 용·희신이면 한 문장 ②이직·연봉 질문에 [이직과 보수]
# 블록(운 지지가 월지·시지의 기·구신 글자를 충하는 시기 / 재성 삼합·반합이 운으로 서는 시기).
# 서술 전용(사건 점수·후보·선별 불변), 기본 ON. 'false'면 줄과 블록이 붙지 않는다.
JOB_MOVE_GAIN_ENABLED: bool = (
    os.environ.get("SAJU_JOB_MOVE_GAIN_ENABLED", "true").strip().lower()
    in ("1", "true", "yes")
)
# 묻는 쪽 가르기(2027-01-01 데굴님 확정 — "점수가 우선인게 아니라 카테고리 분류후 점수순") —
# 사건 후보의 점수는 그 시점에 그 사건이 일어날 가능성의 세기이고 결과의 유불리는 따로 있는 값
# 이다. ①질문이 묻는 쪽(유리 / 불리 / 좋고 나쁨 전체 / 사건이 일어날 시기)을 문자열 표지로 가르고
# ②그 쪽 후보 안에서 가능성 순으로 고르며 ③질문 기간 후보 전체로 센 [기간 구성] 줄과 ④사건 시기
# 질문의 [추천 시기] 줄(가능성 70 이상·결과 유리)을 싣는다. 점수·유불리 값·사건 판정은 바꾸지
# 않는다(선별 순서와 서술 줄만). 기본 ON. 'false'면 종전대로 점수 순 상위 N개다.
ASKED_SIDE_ENABLED: bool = (
    os.environ.get("SAJU_ASKED_SIDE_ENABLED", "true").strip().lower()
    in ("1", "true", "yes")
)
# 결혼 결정 안정 창(2026-12-29 결혼운 강의 대조 — doc/v2_2/EXTERNAL_TEXT_GAP_MARRIAGE_DECISION.md,
# 데굴님 결정: 대운 충은 배경으로만·권고는 세운 충 해에만) — 운 지지가 일지(배우자 자리)를 충하는
# 세운 해와 대운 기간을 엔진이 계산해 결혼 결정·결혼 시기 질문(미혼·연인 맥락)에 싣는다. 세운 충
# 해가 질문 대상 기간에 들면 큰 결정 지시문의 불리 근거로 더한다. 연인·배우자 명식이 붙으면 두
# 사람의 충 해를 나란히 싣는다. 리포트는 관계 기간 섹션(R-05·R-06·R-07·F-17·Y-08)과 궁합 기간
# 섹션(RP-06·RP-07). 서술 전용(사건 점수·선별 불변), 기본 ON. 'false'면 줄이 붙지 않는다.
MARRIAGE_DECISION_WINDOW_ENABLED: bool = (
    os.environ.get("SAJU_MARRIAGE_DECISION_WINDOW_ENABLED", "true").strip().lower()
    in ("1", "true", "yes")
)
# 제방(制方) 층(2026-12-25 데굴님 제공 정리 — "그래 제안대로 진행할께") — 넘치는 물(水)을 막는 흙은
# 글자마다 둑 구실이 다르다: 戊(천간)·戌 = 둑, 未 = 약한 흙둑, 辰·丑 = 물을 품어 제방이 어렵다(己 는
# 정리에 없어 등급 없음). ①원국의 水 세력이 클 때(오행 과다 판정 또는 표면 세력 30% 이상) 원국 흙
# 글자마다 한 줄을 구조 패턴 블록이 실리는 자리에 싣고 ②두 글자 관계 줄의 '土가 水를 누르는 관계'
# 구절에 그 흙 글자의 구실을 적는다(종전에는 丑↔子 에도 '가둔다'). 구조 패턴 성립 조건·용신 판정
# 불변, 서술 전용, 기본 ON. 'false'면 두 자리 모두 종전 그대로.
WATER_DIKE_LAYER_ENABLED: bool = (
    os.environ.get("SAJU_WATER_DIKE_LAYER_ENABLED", "true").strip().lower()
    in ("1", "true", "yes")
)
# 실행 흐름 층(2026-12-26 데굴님 "1. 성향 질문 전체나 리포트 성향 섹션까지 넓혀 2. 가까지만 할께
# 3. 그래" — 새해 목표·게으름 강의 원고 대조) — 일을 시작하고 이어 가고 맺는 속도에 닿는 원국 구조
# 두 칸(편인이 월지를 잡았거나 천간에서 왕성함 / 식신 천간이 용·희신 천간을 합으로 묶음)을 싣는다.
# 게으름·실행력을 직접 물은 질문에는 두 칸이 없어도 '해당 없음' 줄과, 현재 대운·질문 해 세운이
# 기신운일 때의 운 줄(그 해 용신운 달 포함)·답의 틀 지시문을 함께 싣는다. 종합 영역의 성향 질문과
# 리포트 성향 섹션(총운 F-06·직업 테마 J-02)에는 성립한 칸만. 서술 전용(점수·판정 불변), 기본 ON
# (문구·기능층은 노출해야 감수 가능). 'false'면 블록·지시문이 붙지 않는다(질문 분류는 그대로).
EXECUTION_FLOW_LAYER_ENABLED: bool = (
    os.environ.get("SAJU_EXECUTION_FLOW_LAYER_ENABLED", "true").strip().lower()
    in ("1", "true", "yes")
)
# 대운 천간 오행 구간 층·월간·시간 글자 층(2026-12-28 데굴님 승인 — 직업 변동·AI 활용 강의 원고
# 대조) — 대운 천간을 木火 / 土 / 金水 세 묶음으로 나눈 구간과 경계(큰 경계·작은 경계)를 직업 영역의
# 대운·평생·나이대 질문과 직업 테마·총운 대운 페이지에, 월간·시간의 木·水 천간(甲·乙·壬·癸) 판정과
# 그 글자가 대운 천간으로 드는 때를 직업 분야 질문·AI 질문과 적합 분야 섹션에 싣는다. 블록 자체는
# 서술이고 점수 차등은 `STEM_SET_TRANSITION_ENABLED` 가 따로 정한다. 기본 ON(문구·기능층은 노출해야
# 감수 가능). 'false'면 블록·지시문이 붙지 않는다(질문 분류는 그대로).
STEM_PHASE_LAYER_ENABLED: bool = (
    os.environ.get("SAJU_STEM_PHASE_LAYER_ENABLED", "true").strip().lower()
    in ("1", "true", "yes")
)
# 합격 형태 층(2026-12-05 데굴님 "모두 제안대로 진행" — 일간×세운 합격운 강의 대조) — 그 해 세운
# 한 기둥의 십성 조합·지지 12운성(관대)·천을귀인으로 결이 맞는 전형의 형태(필기·작품 심사·면접·
# 조직·자격증·특수 직렬)를 합격·취업 질문과 직업·학업 리포트 기간 섹션에 싣는다. 서술 전용(점수·
# 합격 기류 표지·판정 불변), 기본 ON(문구·기능층은 노출해야 감수 가능). 'false'면 미노출.
EXAM_FORM_LENS_ENABLED: bool = (
    os.environ.get("SAJU_EXAM_FORM_LENS_ENABLED", "true").strip().lower()
    in ("1", "true", "yes")
)
# 시험운 주의 신호 층(2026-12-19 데굴님 "해당 위험을 고지하는게 맞을 것 같아. 위험하니 더 노력이
# 필요하다 식으로" — 합격운 영상 대조) — 그 해 세운의 십성(상관·편재·비견)·지지 12운성(목욕·병·
# 절)·원국 지지와의 형·충·파로 시험운에 불리하게 읽는 해를 알리고 더 챙길 것을 말한다. 시험·학업
# 질문과 학업 리포트 기간 섹션에 싣는다. 서술 전용(점수·합격 기류 표지·판정 불변), 기본 ON.
# 'false'면 미노출.
EXAM_CAUTION_LENS_ENABLED: bool = (
    os.environ.get("SAJU_EXAM_CAUTION_LENS_ENABLED", "true").strip().lower()
    in ("1", "true", "yes")
)
# 성사 뒤 번복 주의 층(2027-01-01 데굴님 "E도 진행해줘" — 실사례 대조) — 세운 천간 상관이 월운 천간
# 정관을 극하는 달(7,200달 중 72달)에 '합격·채용·승진 소식이 와도 확정 절차가 끝날 때까지 더 챙길
# 달'이라고 알린다. 직업·학업 질문과 직업·학업 리포트 기간 섹션에 싣는다. 서술 전용(점수·합격 기류
# 표지·판정 불변), 기본 ON. 'false'면 미노출.
OFFER_REVERSAL_LENS_ENABLED: bool = (
    os.environ.get("SAJU_OFFER_REVERSAL_LENS_ENABLED", "true").strip().lower()
    in ("1", "true", "yes")
)
# 합격의 길 층(2027-01-02 데굴님 "본래자리도 동일 규칙으로 잡아서 진행하자" — 합격 당락 강의 문답
# 대조) — 그 해의 대운·세운 천간이 이 명식에서 생으로 이어지는지(관성·재성·인성, 관성 없고 비겁
# 3개 이상이면 식상), 원국 천간에 드러난 관성을 극하는지(막아 줄 인성 천간이 없을 때)를 합격·취업
# 질문과 직업·학업 리포트 기간 섹션에 싣는다. 서술 전용(점수·합격 기류 표지·판정 불변), 기본 ON.
# 'false'면 미노출.
PASS_PATH_LENS_ENABLED: bool = (
    os.environ.get("SAJU_PASS_PATH_LENS_ENABLED", "true").strip().lower()
    in ("1", "true", "yes")
)
# 면접 날 전용 적합표(2027-01-02 데굴님 "면접날 관련은 다음 내용을 참고해" → "그래 제안대로 진행해")
# — '면접 보기 좋은 날'의 일운 실행 점수에 계약일 십성 표 대신 합격의 길 판정(일진 천간의 쪽 +
# 일지·월지 합·충)을 쓴다. 일진 천간이 원국 천간에 드러난 관성을 극하는 날은 [추천]에서 뺀다.
# 기본 ON. 'false'면 종전(계약일 표).
INTERVIEW_DAY_TABLE_ENABLED: bool = (
    os.environ.get("SAJU_INTERVIEW_DAY_TABLE_ENABLED", "true").strip().lower()
    in ("1", "true", "yes")
)
# 조후 물상 층(2027-01-02 데굴님 "물상풀이시 사주에 수기가 많아 화가 들어와 수를 말려줘서 운이
# 트인다 같은 풀이를 위한 거야. 엔진 가산 목적은 아니야" → "그래 제안대로 진행해") — 원국의 한난·
# 조습 축이 섰을 때 대운·세운 글자가 그 치우침을 덜어 주는지 더하는지를 채팅 말미와 리포트 기간
# 섹션에 싣는다. '풀린다'는 덜어 주는 글자가 용·희신일 때만. 서술 전용(점수·쪽 분류·용신 불변),
# 기본 ON. 'false'면 미노출.
CLIMATE_IMAGE_ENABLED: bool = (
    os.environ.get("SAJU_CLIMATE_IMAGE_ENABLED", "true").strip().lower()
    in ("1", "true", "yes")
)
# 용·희신 겹침 표지(2027-01-01 데굴님 "그래 제안대로 진행해") — 운 기둥의 천간·지지가 같은 용·희신
# 오행이면(운 등급의 용신 태과 규칙 그대로) 사건 후보에 '⚠용·희신 겹침(과함)' 표지를 붙이고 쪽
# 분류를 유리가 아니라 섞임으로 둔다. 운 등급은 '과함'인데 후보는 '유리한 달'로 나가던 어긋남을
# 막는다. 유불리 값·점수·순위 불변(표지·쪽 분류만), 기본 ON. 'false'면 종전 그대로.
OVERFLOW_NUANCE_ENABLED: bool = (
    os.environ.get("SAJU_OVERFLOW_NUANCE_ENABLED", "true").strip().lower()
    in ("1", "true", "yes")
)
# 운 시점의 균형·역할 기록(2027-01-01 데굴님 "그래 그렇게 진행해") — 지위(원국)·균형(운을 더한
# 오행 세력과 일간 쪽 세력)·역할(넘친 오행 기준)을 달마다 계산해 로그에만 남긴다
# (`fortune_balance_shadow`). 점수·서술·LLM 입력 불변, 기본 ON. 'false'면 계산하지 않는다.
FORTUNE_BALANCE_SHADOW_ENABLED: bool = (
    os.environ.get("SAJU_FORTUNE_BALANCE_SHADOW_ENABLED", "true").strip().lower()
    in ("1", "true", "yes")
)

# 운 적용 세력 모델의 층별 무게(2027-01-01 데굴님 "무게는 가 안으로 진행해") — 운 기둥 하나의 단위를
# 층에 따라 달리 둔다. balance = 원국 67 : 대운 15 : 세운 10 : 월운 6(원국 합 100 기준 대운 22.4 ·
# 세운 14.9 · 월운 9.0 단위), equal = 종전(층과 무관하게 27.5 단위). 서열(대운 ≥ 세운 > 월운)의
# 근거는 doc/v2_2/LUCK_LAYER_LITERATURE_20261229.md §5, 수치는 설계값이다. 구조 상태(신규·발동·
# 해소·강화·완화) 판정에만 닿고 사건 점수·운 등급에는 닿지 않는다.
TRANSIT_LAYER_WEIGHT_MODE: str = (
    os.environ.get("SAJU_TRANSIT_LAYER_WEIGHT_MODE", "balance").strip().lower() or "balance"
)
# 운 글자가 원국 글자를 묶거나(합반·합거) 옮기거나(合化) 깎는(충) 양에도 그 운 층의 배수를 곱한다
# (2027-01-01 데굴님 "묶임의 경우 층배수가 맞아보이네"). 종전에는 층 배수가 운 글자가 더하는
# 단위에만 먹혀, 월운 글자 하나(9.0 단위)가 원국 월지(30 단위)를 통째로 지웠다. 한 원국 글자에 여러
# 층이 걸리면 가장 큰 배수를 쓴다. 글자의 '작용 중' 판정은 바꾸지 않는다(세력만). 'false'면 종전.
TRANSIT_BIND_LAYER_WEIGHT: bool = (
    os.environ.get("SAJU_TRANSIT_BIND_LAYER_WEIGHT", "true").strip().lower()
    in ("1", "true", "yes")
)
# 원국 공부 구조 층(2026-12-19 데굴님 "제안대로 진행" — 합격운 영상 대조) — 월지(본기 십성·지장간
# 투간)와 연주(인성·연지 12운성·공망)로 '공부라는 길로 풀리는 구조인가'를 시험·학업 질문과 학업
# 리포트 원국 섹션에 싣는다. 서술 전용(점수·판정 불변), 기본 ON. 'false'면 미노출.
STUDY_STRUCTURE_ENABLED: bool = (
    os.environ.get("SAJU_STUDY_STRUCTURE_ENABLED", "true").strip().lower()
    in ("1", "true", "yes")
)
# 부동산 매매 결 층(2026-12-19 데굴님 "그래 제안대로 진행할께" — 부동산 매매운 영상 대조) — 부동산
# 거래 질문에 거래 방향·명의자 안내 지시문과, 인성 운을 바탕으로 그 안에 드는 운의 십성·원국
# 자리와의 만남으로 본 [부동산 매매 결] 블록을 싣는다. 서술 전용(점수·사건 후보 선별 불변), 기본 ON.
# 'false'면 미노출.
REAL_ESTATE_DEAL_LENS_ENABLED: bool = (
    os.environ.get("SAJU_REAL_ESTATE_DEAL_LENS_ENABLED", "true").strip().lower()
    in ("1", "true", "yes")
)
# 세운 12신살 결 층(2026-11-21 데굴님 "권고대로 진행") — 그 해 세운 지지가 띠(연지)·일지 삼합국에서
# 놓인 12신살의 결(장면·태도)을 연 총운·연 단위 질문·한해 리포트 세운 블록에 싣는다. 서술 전용
# (점수·판정 불변), 기본 ON(문구·기능층은 노출해야 감수 가능). 'false'면 미노출.
YEAR_SINSAL_FLOW_ENABLED: bool = (
    os.environ.get("SAJU_YEAR_SINSAL_FLOW_ENABLED", "true").strip().lower()
    in ("1", "true", "yes")
)
# 입사 뒤 재직 기간 가능성 줄(2026-11-18 데굴님 "이 시점 입사의 경우 장기 재직할 수도 있다 정도의
# 뉘앙스로 사용자에게 제공") — 입사·이직 진입 후보 기간의 세운에 용신 군 글자가 오면 가능성 한 문장
# 지시를 싣는다. 한 사람 이력에서만 확인된 반복이라 규칙·등급이 아닌 서술 전용(점수·배정 불변),
# 기본 ON(문구층은 노출해야 감수 가능). 'false'면 미노출.
# 2026-11-18 데굴님 제공 규칙 3종 — 서술 전용(점수·사건 후보 불변), 기본 ON(실답 검수 대상).
# ① 투자 매수 시점 참고(월운 천간 癸·甲 달) ② 궁합 오행 관계(내가 생하는 오행 / 나를 극하는
# 오행 — 궁합 엔진 본 신호) ③ 태어난 계절 기준 길흉 구간.
INVEST_MONTH_ADVICE_ENABLED: bool = (
    os.environ.get("SAJU_INVEST_MONTH_ADVICE_ENABLED", "true").strip().lower()
    in ("1", "true", "yes")
)
COMPAT_ELEMENT_AFFINITY_ENABLED: bool = (
    os.environ.get("SAJU_COMPAT_ELEMENT_AFFINITY_ENABLED", "true").strip().lower()
    in ("1", "true", "yes")
)
SEASON_FORTUNE_LINE_ENABLED: bool = (
    os.environ.get("SAJU_SEASON_FORTUNE_LINE_ENABLED", "true").strip().lower()
    in ("1", "true", "yes")
)
# 생활 장면 어휘 층(2026-11-28 데굴님 승인 — doc/v2_2/EXTERNAL_TEXT_GAP_CHOI_LIVE.md).
# 명식 해석 자료 끝에 일간·강약·십성군·신살·공망·충의 장면/대하는 법/놀림 소재 발췌와
# 사용 규칙을 싣는다. 서술 전용(점수·판정·후보 선별 불변). 끄면 발췌가 붙지 않아 종전
# 프롬프트와 같다.
SCENE_VOCAB_ENABLED: bool = (
    os.environ.get("SAJU_SCENE_VOCAB_ENABLED", "true").strip().lower()
    in ("1", "true", "yes")
)
# 재물을 키우는 행동 층(2026-12-01 데굴님 제공 규칙) — 정재 천간의 장생지와 그 지지의 십성으로
# 재물을 키우는 행동을 고르고, 그 글자가 원국에 놓인 자리의 시기와 대운·세운·월운·일운 도래를
# 서술한다.
# 서술 전용(점수·판정·후보 선별 불변). 끄면 줄이 붙지 않아 종전 프롬프트와 같다. 오늘의 운세 일간
# 팁(화면 문장)은 이 플래그와 무관하게 서비스가 싣는다.
WEALTH_GROWTH_ENABLED: bool = (
    os.environ.get("SAJU_WEALTH_GROWTH_ENABLED", "true").strip().lower()
    in ("1", "true", "yes")
)
# 재물 창고 층(2026-12-10 외부 강의 대조, doc/v2_2/EXTERNAL_TEXT_GAP_WEALTH_STORAGE_YEAR.md) —
# 원국의 재물 창고 갖춤(천간 재성·창고 글자·재성의 뿌리), 그 해의 운이 창고를 건드리는 작용,
# 재성 기운이 드는 세운의 이어짐, 치르는 것·쓰는 법을 서술한다. 서술 전용(점수·택일·후보 선별
# 불변). 끄면 원국 줄·기간 블록·대운 페이지 줄·오늘의 운세 조건 줄이 모두 붙지 않아 종전 출력과
# 같다.
WEALTH_STORAGE_ENABLED: bool = (
    os.environ.get("SAJU_WEALTH_STORAGE_ENABLED", "true").strip().lower()
    in ("1", "true", "yes")
)
# 횡재 조건 대조 층(2026-12-20 외부 강의 대조, doc/v2_2/EXTERNAL_TEXT_GAP_LOTTO_LECTURE.md) —
# 원국이 갖춘 횡재 조건(일간의 감당·편재·편인)과 그 조건이 서는 대운·세운(받침이 드는 대운·편재/
# 식신 유입·재성의 합 계기·재성 충·형 주의)을 서술한다. 서술 전용(점수·택일·후보 선별 불변).
# 끄면 채팅 횡재 질문 말미 블록과 리포트 재물 섹션 줄이 붙지 않아 종전 프롬프트와 같다.
WINDFALL_CONDITION_ENABLED: bool = (
    os.environ.get("SAJU_WINDFALL_CONDITION_ENABLED", "true").strip().lower()
    in ("1", "true", "yes")
)
# 12신살 관점의 로또 풀이(2026-12-24 데굴님 제공 풀이, doc/v2_2/WINDFALL_SIGNAL_REVIEW.md §12) —
# 일지 기준 천살 대운·반안살 방향·망신 달을 횡재 조건 블록 뒤에 서술한다(달별 대조 줄에는 표지만).
# 오늘의 운세 이번 달 패널의 조건 줄도 이 플래그를 본다. 서술 전용(점수·달 등급·택일 불변).
# 끄면 줄·표지·조건 줄이 붙지 않아 종전 프롬프트·패널과 같다.
WINDFALL_SINSAL_ENABLED: bool = (
    os.environ.get("SAJU_WINDFALL_SINSAL_ENABLED", "true").strip().lower()
    in ("1", "true", "yes")
)
# 십성 속칭 확인(2026-12-10, doc/v2_2/EXTERNAL_TEXT_GAP_CHOI_SERIES_20261203.md §15) — 질문이
# '무관녀·관다남·식다녀' 같은 말을 쓰면 대상 명식의 엔진 값(십성군 가시 글자 수·자리·성별)과 맞춰 본
# 판정 줄을 채팅 말미에 싣고, 곁들임 한마디가 그 조건의 줄을 먼저 고르게 한다. 서술 전용 — 점수·
# 판정 불관여. 끄면 블록과 우선 고르기가 빠져 종전과 같다.
TEN_GOD_SLANG_ENABLED: bool = (
    os.environ.get("SAJU_TEN_GOD_SLANG_ENABLED", "true").strip().lower()
    in ("1", "true", "yes")
)
# 궁위 삶의 자리(2026-12-10, 같은 문서 §15) — 명식 구조 블록에 네 자리를 '내가 고른 정도'로 읽는
# 범례 한 줄과 사용 규칙을 싣는다(연주 = 태어난 시대, 월주 = 한 번 고른 사회, 일주 = 가장 사적인
# 관계, 시주 = 내가 만든 것). 나이로 자리를 배정하지 않는다. 서술 전용. 끄면 두 줄이 빠진다.
PALACE_LIFE_SCOPE_ENABLED: bool = (
    os.environ.get("SAJU_PALACE_LIFE_SCOPE_ENABLED", "true").strip().lower()
    in ("1", "true", "yes")
)
# 말맛 사전(2026-12-01 생활 장면 어휘 층 3차, doc/v2_2/EXTERNAL_TEXT_GAP_CHOI_LIVE.md §12) — 대상별
# 직설 장면·놀림을 질문 영역에 맞춰 고른 '곁들임 한마디' 블록(채팅 말미·리포트 도메인 섹션)과 오늘의
# 운세 일주 카드·일간 탭의 한마디. 서술 전용 — 점수·판정 불관여. 끄면 블록과 한마디가 빠져 종전과
# 같다(명식 해석 자료 끝의 고정 장면 발췌는 `SCENE_VOCAB_ENABLED` 가 맡는다).
SCENE_BANK_ENABLED: bool = (
    os.environ.get("SAJU_SCENE_BANK_ENABLED", "true").strip().lower()
    in ("1", "true", "yes")
)
# 답의 틀·상담 화법(2026-12-01 전화 상담 대조, doc/v2_2/EXTERNAL_TEXT_GAP_CHOI_LIVE.md §14) —
# 고르기·해낼 수 있나 질문의 답 순서(판단 먼저, 달 이야기는 뒤)와 화법 지시문 3종(바라는 답과
# 판정이 다를 때·옆자리 제안·부딪친 이야기). 서술 전용 — 점수·사건 선별·달 배정 불관여. 끄면
# 지시문과 적성 근거 덧붙임이 빠져 종전과 같다(파서의 표지 필드는 그대로 선다).
COUNSEL_FRAME_ENABLED: bool = (
    os.environ.get("SAJU_COUNSEL_FRAME_ENABLED", "true").strip().lower()
    in ("1", "true", "yes")
)
# 운의 단계 문구(2026-12-02 라이브·전화 상담 대조, doc/v2_2/EXTERNAL_TEXT_GAP_CHOI_LIVE.md §15) —
# ①대운과 나이대(공부할 나이의 인성 대운·일할 나이의 관성 대운·아이 기를 나이의 식상 대운, 나이
# 구간은 데굴님 지정) ②세운 천간이 넘어가는 해(비겁→식상·식상→재성·재성→관성 세 쌍). 서술 전용 —
# 점수·사건 선별 불관여. 끄면 두 줄이 빠져 종전과 같다.
LUCK_PHASE_ENABLED: bool = (
    os.environ.get("SAJU_LUCK_PHASE_ENABLED", "true").strip().lower()
    in ("1", "true", "yes")
)
# 부부·이혼 상담 영상 대조층(2026-12-18 데굴님 승인,
# doc/v2_2/EXTERNAL_TEXT_GAP_DIVORCE_COUNSEL.md) — 이혼 답 2축 계약·배우자 외도 질문의 답 형태·
# 폭력 언급 시 안전 안내·소통 고민과 돈을 따로 관리하는 고민의 조언 형태·인연 시기의 행동·
# [부부 운 결](여성 관성 × 운 겁재, 배우자궁 충)·본인 대운 전환·일간 실행 결·만난 해의 운·두 사람
# 대운 방향과 일간 천간 합·상생 다섯 쌍·태어난 계절. 서술 전용 — 점수·사건 선별·궁합 신호
# 불관여. 끄면 지시문과 줄이 빠져 종전과 같다(파서의 도메인 교정은 그대로다).
MARITAL_COUNSEL_ENABLED: bool = (
    os.environ.get("SAJU_MARITAL_COUNSEL_ENABLED", "true").strip().lower()
    in ("1", "true", "yes")
)
# 두 사람 교차 작용표(2026-12-22 데굴님 승인,
# doc/v2_2/EXTERNAL_TEXT_GAP_CHOI_SERIES_20261203.md §16) — 궁합 블록(채팅·리포트)에 두 명식의 네
# 기둥을 자리별로 맞댄 [두 사람 교차 작용표](같은 자리 작용·다른 자리 건수·둘이 모여 갖춰진 삼합과
# 삼형·천을귀인 교차), 합·충·극·삼합·원진·귀인을 묻는 두 사람 질문의 [물은 작용] 줄, 두 사람 사이
# 한마디의 새 조건 줄(일간끼리 합·충·극, 일지 파, 육합 쌍, 삼합·삼형, 같은 일주)을 싣는다. 서술
# 전용 — 궁합의 보완·마찰 수와 끌림 등급 불관여. 끄면 그 블록과 줄이 빠져 종전과 같다(파서의
# 두 사람 구조 질문 분류는 그대로다).
PAIR_CROSS_ENABLED: bool = (
    os.environ.get("SAJU_PAIR_CROSS_ENABLED", "true").strip().lower()
    in ("1", "true", "yes")
)
# 오행 상태별 몸의 신호 층(2026-12-18 데굴님 승인,
# doc/v2_2/EXTERNAL_TEXT_GAP_HEALTH_ELEMENT_SIGNS.md) — 건강 질문·리포트 건강 섹션에 [오행 상태와
# 몸의 신호] 블록(장부 대응 / 과다·부족 오행의 몸 신호 / 운에서의 자극)과 '검진은 이상 없는데
# 불편한' 질문의 답 형태 지시문을 싣는다. 서술 전용 — 점수·사건 선별·위험 등급 불관여. 끄면 그
# 블록과 지시문만 빠진다(파서의 건강 영역 문형과 병명 정책 문구는 그대로다).
HEALTH_ELEMENT_SIGNS_ENABLED: bool = (
    os.environ.get("SAJU_HEALTH_ELEMENT_SIGNS_ENABLED", "true").strip().lower()
    in ("1", "true", "yes")
)
# 대운 활동 방향 블록(2026-12-17 데굴님 결정, doc/v2_2/TWELVE_STAGE_MOTION.md) — 일간 기준 12운성을
# 활동 방식의 축(밖으로 뻗는 때 / 안으로 다지는 때)으로 읽어 채팅·리포트 기간 섹션·총운 대운별
# 페이지에 싣는다. 서술 전용 — 점수·사건 선별·용신 판정 불관여. 끄면 그 블록만 빠진다(인생 그래프의
# 선·띠는 이 플래그와 무관하게 새 규격을 따른다).
STAGE_MOTION_ENABLED: bool = (
    os.environ.get("SAJU_STAGE_MOTION_ENABLED", "true").strip().lower()
    in ("1", "true", "yes")
)
ENTRY_TENURE_NOTE_ENABLED: bool = (
    os.environ.get("SAJU_ENTRY_TENURE_NOTE_ENABLED", "true").strip().lower()
    in ("1", "true", "yes")
)
# 세운 육신별 사건 신호 5계열(외부 교재 6장 대조, 2026-10-15) — 기본 ON(데굴님 원칙: 적용 후 감수).
YEARLY_TEN_GOD_SIGNALS_ENABLED: bool = (
    os.environ.get("SAJU_YEARLY_TEN_GOD_SIGNALS_ENABLED", "true").strip().lower()
    in ("1", "true", "yes")
)
# 용신 배율 품질군 차등(2026-10-15 데굴님 승인): 'off'(기본)=기존 일괄 배율 / 'a'=유익형 1.10 /
# 'b'=유익형 1.20(그 외 1.00). 값은 85사례 off/a/b 재생으로 비교해 정한다 — 측정 전 운영 ON 금지.
YONG_TIER_MODES: tuple[str, ...] = ("off", "a", "b")
YONG_TIERED_MULTIPLIER_MODE: str = (
    os.environ.get("SAJU_YONG_TIERED_MULTIPLIER_MODE", "off").strip().lower() or "off"
)
# 탐합망충(貪合忘沖, 2026-10-25 데굴님 승인 — 합 체계 대조 P0-4): 운 충의 구성 지지가 같은 기간
# 육합으로 묶여 있으면 이동형 후보(career_change·relocation) 발동을 약화. 사전
# events/*.json 의 `relationAlso: six_combination` 감점이 소비자 없이 사문이던 것을 되살리되,
# 통설이 '자동 우선'이 아니라 비교라 **shadow(로그·계량만)** 가 기본이고, `apply` 는 85사례
# 적중률 비교 후 데굴님 결정으로만 켠다. off=로그도 없음.
TAMHAP_MANGCHUNG_MODES = ("off", "shadow", "apply")
TAMHAP_MANGCHUNG_MODE: str = (
    os.environ.get("SAJU_TAMHAP_MANGCHUNG_MODE", "shadow").strip().lower() or "shadow"
)
# 운↔운 충 → 이동형 후보 보조 가산(2026-10-15 승인, 선택 항목). 기본 OFF.
TRANSIT_CLASH_SUPPORT_ENABLED: bool = _env_flag("SAJU_TRANSIT_CLASH_SUPPORT_ENABLED")
# 강충 방향(2026-11-07 충 강의 대조 — 데굴님 "측정 후 ON"): 운 지지 오행이 원국 피격 지지 오행을
# 극하고(金→木·水→火) 그 글자가 원국에서 고립(같은 오행 가시 글자 없음)이면 수술·사고·이별·
# 급작스러운 퇴직 계열 후보(health_attention·relationship_change·career_change) 점수 ×(1+0.15).
# 점수 규칙이라
# **shadow(로그·계량만)** 가 기본이고 `apply` 는 85사례 적중률 비교 후 데굴님 결정으로만 켠다.
CLASH_DIRECTION_MODES = ("off", "shadow", "apply")
CLASH_DIRECTION_MODE: str = (
    os.environ.get("SAJU_CLASH_DIRECTION_MODE", "shadow").strip().lower() or "shadow"
)
CLASH_DIRECTION_BONUS: float = 0.15
# 역할별 사건 전환 시드(2026-10-16 데굴님 확정 6규칙 — 상관·편관·편인 용신 운 / 정관·정인·식신 기신
# 운). 점수 규칙이라 기본 OFF — 85사례 재생 적중률·실사례로 규칙별 ON 을 정한다(문구층은 플래그와
# 무관하게 항상 노출).
ROLE_EVENT_SEED_ENABLED: bool = _env_flag("SAJU_ROLE_EVENT_SEED_ENABLED")
# 식상+관성 운 × 이동 동반 신호(역마·충·합) → 이사(relocation) 시드(2026-11-18 데굴님 승인 — 기준
# 회귀 사례 2025-08 甲申월 이사). 점수 규칙이라 기본 OFF — 85사례 재생·이동 시기 백테스트로 ON 을
# 정한다(EMPLOYMENT_HISTORY_CALIBRATION.md §9-1c).
RELOCATION_MOBILITY_SEED_ENABLED: bool = _env_flag("SAJU_RELOCATION_MOBILITY_SEED_ENABLED")
# 외부 강의 번역 시드(2026-10-29 데굴님 결정 — 원국×운 상관견관 환경형/자기형·겁재 역할 무관
# 이동·편인 휴직 career_leave). 점수 규칙이라 기본 OFF — 85사례 재생·생애 사건 원장 적중률로
# 규칙별 ON 을 정한다(문구층은 플래그와 무관하게 항상 노출).
CAREER_EXIT_SEED_ENABLED: bool = _env_flag("SAJU_CAREER_EXIT_SEED_ENABLED")
# 대운 천간 오행 경계의 교운 가중 차등(2026-12-28 데굴님 "풀이로만 끝내지 말고 점수, 시기 판정에도
# 반영해줘" — 직업 변동 강의 대조). 직업 전환 사건 키(career_change·job_gain·business_start)의 교운
# 가중 α 를 가장 가까운 교운의 경계 종류로 바꾼다(사전 event_engine/stem_set_transition.json:
# 큰 경계·작은 경계·같은 오행). 순위축(raw_score)만 달라지고 display score·사건 종류는 그대로다.
# 점수 규칙이라 코드 기본은 OFF이고 `.env.beta` 에서 켠다(측정 doc/v2_2/
# EXTERNAL_TEXT_GAP_STEM_PHASE_LECTURE.md §4).
STEM_SET_TRANSITION_ENABLED: bool = _env_flag("SAJU_STEM_SET_TRANSITION_ENABLED")
# 재물 강의(2026-10-29) — 원국 한쪽 + 운 천간 다른 한쪽 식상생재를 횡재 발동으로 인정. 점수 규칙이라
# 기본 OFF — 85사례 재생으로 ON 을 정한다(문구층 wealth_lecture 는 플래그 무관 노출).
WEALTH_NATAL_COMPLEMENT_ENABLED: bool = _env_flag("SAJU_WEALTH_NATAL_COMPLEMENT_ENABLED")
# 창고 층(2026-11-13) — 재물 '묘고 충개고' 발동을 재성이 든 창고(재고)가 충으로 열릴 때만 인정.
# 점수 규칙이라 기본 OFF — 85사례 재생 수치를 보고 데굴님이 ON 을 정한다(서술층 storage_gates 는
# 플래그와 무관하게 노출).
WEALTH_STORAGE_STRICT_ENABLED: bool = _env_flag("SAJU_WEALTH_STORAGE_STRICT_ENABLED")
# 공망 점수 규칙 측정용 비활성 플래그(2026-10-23 P4) — 기본 false = 기존 동작 그대로. 사례집 적중률
# 비교(ON/OFF)에만 쓰고, 운영 OFF 전환은 측정 결과로 데굴님이 결정한다.
#   GONGMANG_CLASH_DELAY_DISABLED: 이벤트 게이트의 공망 충발 감점(−10)·지연(DELAY)을 끈다.
#   TRANSIT_VOID_DISCOUNT_DISABLED: 세운·월운·일운 지지가 공망 글자(전실)일 때의 지지 점수
#   ×0.60 감산을 끈다.
GONGMANG_CLASH_DELAY_DISABLED: bool = _env_flag("SAJU_GONGMANG_CLASH_DELAY_DISABLED")
TRANSIT_VOID_DISCOUNT_DISABLED: bool = _env_flag("SAJU_TRANSIT_VOID_DISCOUNT_DISABLED")

# ── 버전 태그(계측·회귀 비교용) ─────────────────────────────────────────────
FORTUNE_LOGIC_VERSION = "period_hierarchy_v2"
RELATION_SEMANTICS_VERSION = "relation_semantics_v1"
PILLAR_ROLE_VERSION = "stem40_branch60_v1"
SIGNAL_POLARITY_VERSION = "interaction_owned_v1"

# ── 운주 천간·지지 가중 ────────────────────────────────────────────────────
# 전 층위 공통 초기값(데굴님 확정) — 월운만 0.35/0.65로 두는 예외는 두지 않는다.
# 이 값은 **점수에 쓰지 않는다**: 연·월·일 계층 요약, 같은 층위 내 정렬, LLM grounding
# 전용이다. 점수에 쓰면 신호 polarity와 용희기구한 정보가 이중 반영된다(데굴님 확정).
# 사용자 피드백으로는 0.40과 0.35를 변별할 수 없으므로 튜닝 파라미터가 아니라 다음
# 버전까지 고정된 정책값으로 취급한다.
PILLAR_ROLE_WEIGHT: dict[str, float] = {"stem": 0.40, "branch": 0.60}


def validate_flags() -> None:
    """플래그 조합 불변식 — 무효 조합이면 기동을 차단하고, 위험 조합은 경고한다.

    점수만 V2인데 설명은 V1 계층 구조를 쓰면 서술과 점수가 다시 어긋나므로,
    polarity V2는 계층형 grounding을 반드시 동반해야 한다.

    Raises:
        ConfigurationError: polarity V2가 계층형 grounding 없이 켜진 경우.
    """
    if YONG_TIERED_MULTIPLIER_MODE not in YONG_TIER_MODES:
        raise ConfigurationError(
            "SAJU_YONG_TIERED_MULTIPLIER_MODE 는 off|a|b 중 하나여야 한다: "
            f"{YONG_TIERED_MULTIPLIER_MODE!r}"
        )
    if TAMHAP_MANGCHUNG_MODE not in TAMHAP_MANGCHUNG_MODES:
        raise ConfigurationError(
            "SAJU_TAMHAP_MANGCHUNG_MODE 는 off|shadow|apply 중 하나여야 한다: "
            f"{TAMHAP_MANGCHUNG_MODE!r}"
        )
    if PILLAR_POLARITY_V2_ENABLED and not PERIOD_HIERARCHY_ENABLED:
        raise ConfigurationError(
            "SAJU_PILLAR_POLARITY_V2_ENABLED는 SAJU_PERIOD_HIERARCHY_ENABLED를 "
            "함께 켜야 한다 — 점수만 V2이고 설명이 V1이면 서술과 점수가 어긋난다."
        )
    if RELATION_SEMANTIC_PATCH_ENABLED and not SAFE_TEMPLATE_FALLBACK_ENABLED:
        # 안전 템플릿은 비용 기능이 아니라 사실 오류를 막는 최종 안전장치다. 재호출
        # 비용도 없으므로 개별로 끌 실익이 없다(2026-07-27 데굴님 확정).
        raise ConfigurationError(
            "SAJU_RELATION_SEMANTIC_PATCH_ENABLED는 SAJU_SAFE_TEMPLATE_FALLBACK_ENABLED를 "
            "함께 켜야 한다 — 패치 실패 시 미교정 모순이 그대로 전달된다."
        )
    if PERIOD_HIERARCHY_ENABLED and not RELATION_SEMANTIC_PATCH_ENABLED:
        logging.getLogger(__name__).warning(
            "relation_semantic_patch_off — 계층형 grounding이 켜졌으나 관계 의미 패치가 "
            "꺼져 있다. 엔진 판정을 뒤집은 서술이 교정 없이 사용자에게 노출될 수 있다."
        )


def active_versions() -> dict[str, str | bool]:
    """이번 응답이 어떤 논리 버전으로 생성됐는지 — 계측 로그에 실린다."""
    return {
        "fortune_logic_version": FORTUNE_LOGIC_VERSION
        if PERIOD_HIERARCHY_ENABLED else "v1",
        "relation_semantics_version": RELATION_SEMANTICS_VERSION
        if RELATION_SEMANTIC_PATCH_ENABLED else "off",
        "pillar_role_version": PILLAR_ROLE_VERSION,
        "signal_polarity_version": SIGNAL_POLARITY_VERSION
        if PILLAR_POLARITY_V2_ENABLED else "legacy_pillar_label",
        "relation_semantic_patch_enabled": RELATION_SEMANTIC_PATCH_ENABLED,
        "period_hierarchy_enabled": PERIOD_HIERARCHY_ENABLED,
        "pillar_polarity_v2_enabled": PILLAR_POLARITY_V2_ENABLED,
        "safe_template_fallback_enabled": SAFE_TEMPLATE_FALLBACK_ENABLED,
        "local_adverse_only_enabled": LOCAL_ADVERSE_ONLY_ENABLED,
        "event_local_trigger_gate_enabled": EVENT_LOCAL_TRIGGER_GATE_ENABLED,
        "event_process_dual_run_enabled": EVENT_PROCESS_DUAL_RUN_ENABLED,
        "month_coverage_audit_enabled": MONTH_COVERAGE_AUDIT_ENABLED,
        "hap_mitigation_enabled": HAP_MITIGATION_ENABLED,
        "relation_terms_v2_enabled": RELATION_TERMS_V2_ENABLED,
        "event_lexicon_enabled": EVENT_LEXICON_ENABLED,
        "structure_background_enabled": STRUCTURE_BACKGROUND_ENABLED,
        "opportunity_enabled": OPPORTUNITY_ENABLED,
        "risk_aux_amplifier_enabled": RISK_AUX_AMPLIFIER_ENABLED,
        "risk_aux_revived_sinsal_enabled": RISK_AUX_REVIVED_SINSAL_ENABLED,
        "health_window_channel_enabled": HEALTH_WINDOW_CHANNEL_ENABLED,
        "peer_yongsin_mobility_enabled": PEER_YONGSIN_MOBILITY_ENABLED,
        "peer_gisin_mobility_enabled": PEER_GISIN_MOBILITY_ENABLED,
        "personal_glyph_score_enabled": PERSONAL_GLYPH_SCORE_ENABLED,
        "yearly_ten_god_signals_enabled": YEARLY_TEN_GOD_SIGNALS_ENABLED,
        "tamhap_mangchung_mode": TAMHAP_MANGCHUNG_MODE,
        "double_clash_flag_enabled": DOUBLE_CLASH_FLAG_ENABLED,
        "yong_tiered_multiplier_mode": YONG_TIERED_MULTIPLIER_MODE,
        "transit_clash_support_enabled": TRANSIT_CLASH_SUPPORT_ENABLED,
        "role_event_seed_enabled": ROLE_EVENT_SEED_ENABLED,
        "career_exit_seed_enabled": CAREER_EXIT_SEED_ENABLED,
        "stem_set_transition_enabled": STEM_SET_TRANSITION_ENABLED,
        "relocation_mobility_seed_enabled": RELOCATION_MOBILITY_SEED_ENABLED,
        "wealth_natal_complement_enabled": WEALTH_NATAL_COMPLEMENT_ENABLED,
        "wealth_storage_strict_enabled": WEALTH_STORAGE_STRICT_ENABLED,
        "sewoon_daewoon_context_enabled": SEWOON_DAEWOON_CONTEXT_ENABLED,
        "transit_hidden_stem_enabled": TRANSIT_HIDDEN_STEM_ENABLED,
        "jeolgi_parent_month_enabled": JEOLGI_PARENT_MONTH_ENABLED,
        "jeolgi_parent_year_enabled": JEOLGI_PARENT_YEAR_ENABLED,
        "domain_family_scope_enabled": DOMAIN_FAMILY_SCOPE_ENABLED,
        "relation_hit_dedup_enabled": RELATION_HIT_DEDUP_ENABLED,
        "period_other_signals_enabled": PERIOD_OTHER_SIGNALS_ENABLED,
        "natal_luck_role_block_enabled": NATAL_LUCK_ROLE_BLOCK_ENABLED,
        "axis_lens_block_enabled": AXIS_LENS_BLOCK_ENABLED,
        "ten_god_element_layer_enabled": TEN_GOD_ELEMENT_LAYER_ENABLED,
        "ten_god_position_layer_enabled": TEN_GOD_POSITION_LAYER_ENABLED,
        "amjang_ten_god_layer_enabled": AMJANG_TEN_GOD_LAYER_ENABLED,
        "stem_pair_image_layer_enabled": STEM_PAIR_IMAGE_LAYER_ENABLED,
        "daewoon_natal_relation_block_enabled": DAEWOON_NATAL_RELATION_BLOCK_ENABLED,
        "luck_layer_stem_control_block_enabled": LUCK_LAYER_STEM_CONTROL_BLOCK_ENABLED,
        "relation_gap_mark_enabled": RELATION_GAP_MARK_ENABLED,
        "structure_leg_position_note_enabled": STRUCTURE_LEG_POSITION_NOTE_ENABLED,
        "stem_root_note_enabled": STEM_ROOT_NOTE_ENABLED,
        "job_move_gain_enabled": JOB_MOVE_GAIN_ENABLED,
        "asked_side_enabled": ASKED_SIDE_ENABLED,
        "marriage_decision_window_enabled": MARRIAGE_DECISION_WINDOW_ENABLED,
        "water_dike_layer_enabled": WATER_DIKE_LAYER_ENABLED,
        "execution_flow_layer_enabled": EXECUTION_FLOW_LAYER_ENABLED,
        "stem_phase_layer_enabled": STEM_PHASE_LAYER_ENABLED,
        "exam_form_lens_enabled": EXAM_FORM_LENS_ENABLED,
        "exam_caution_lens_enabled": EXAM_CAUTION_LENS_ENABLED,
        "pass_path_lens_enabled": PASS_PATH_LENS_ENABLED,
        "interview_day_table_enabled": INTERVIEW_DAY_TABLE_ENABLED,
        "climate_image_enabled": CLIMATE_IMAGE_ENABLED,
        "study_structure_enabled": STUDY_STRUCTURE_ENABLED,
        "real_estate_deal_lens_enabled": REAL_ESTATE_DEAL_LENS_ENABLED,
        "year_sinsal_flow_enabled": YEAR_SINSAL_FLOW_ENABLED,
        "entry_tenure_note_enabled": ENTRY_TENURE_NOTE_ENABLED,
        "invest_month_advice_enabled": INVEST_MONTH_ADVICE_ENABLED,
        "compat_element_affinity_enabled": COMPAT_ELEMENT_AFFINITY_ENABLED,
        "season_fortune_line_enabled": SEASON_FORTUNE_LINE_ENABLED,
        "scene_vocab_enabled": SCENE_VOCAB_ENABLED,
        "wealth_growth_enabled": WEALTH_GROWTH_ENABLED,
        "wealth_storage_enabled": WEALTH_STORAGE_ENABLED,
        "windfall_condition_enabled": WINDFALL_CONDITION_ENABLED,
        "windfall_sinsal_enabled": WINDFALL_SINSAL_ENABLED,
        "scene_bank_enabled": SCENE_BANK_ENABLED,
        "ten_god_slang_enabled": TEN_GOD_SLANG_ENABLED,
        "palace_life_scope_enabled": PALACE_LIFE_SCOPE_ENABLED,
        "counsel_frame_enabled": COUNSEL_FRAME_ENABLED,
        "luck_phase_enabled": LUCK_PHASE_ENABLED,
        "stage_motion_enabled": STAGE_MOTION_ENABLED,
        "marital_counsel_enabled": MARITAL_COUNSEL_ENABLED,
        "pair_cross_enabled": PAIR_CROSS_ENABLED,
        "health_element_signs_enabled": HEALTH_ELEMENT_SIGNS_ENABLED,
        # LLM 재호출은 설계상 존재하지 않는다(요청당 1회 고정) — 계측 계약으로 못박는다.
        "llm_retry_policy": "none",
    }


validate_flags()
