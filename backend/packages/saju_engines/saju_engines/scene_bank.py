"""말맛 사전 — 질문 영역에 맞춰 곁들이는 직설·놀림 한마디(2026-12-01 생활 장면 어휘 층 3차).

데굴님: "사용자들은 다소 직설적이고 원색적인 내용이나 성격적인부분에서 단정지어 놀리는 콘텐츠를
좋아하는 경향이 있어. 그리고 스크립트 내에서도 하나의 주제를 집중 설명하는 것이 아니라 대화
중간중간 불쑥 튀어나오는 경우가 많네." (doc/v2_2/EXTERNAL_TEXT_GAP_CHOI_LIVE.md §12)

1·2차 장면 층(`scene_vocab`)은 명식 해석 자료 끝에 고정 순서로 붙고 사람됨을 묻는 질문에서만 쓰였다.
이 모듈은
- 대상별 여러 줄의 직설 장면·놀림·대하는 법·권하는 행동을 **한 사전**
  (`interpretations/scene_bank.json`)에 두고,
- 줄마다 성립 조건(`when`)과 생활 영역(`topics`)을 붙여,
- 질문 영역에 맞는 줄만 골라 '곁들임 한마디' 블록으로 낸다(채팅 말미 블록·리포트 도메인 섹션).
오늘의 운세 일주 카드 한마디·일간 탭 한마디도 같은 사전에서 `daily` 표지가 붙은 놀림 줄을 돌려 쓴다.

원칙
- 서술 전용이다. 점수·판정·간지·날짜·사건 선별에 관여하지 않는다.
- `when` 은 엔진이 이미 판정한 값(일간·지지·십성군 가시 글자 수·강약 등급·신살·공망·원국 관계)과
  글자의 있고 없음만 읽는다. 새 성립 판정을 만들지 않는다.
- 미성년 세션에는 `intimacy` 영역 줄을 내지 않는다(docs/08 G2 보호 규칙).

4차(2026-12-01, 같은 문서 §13): 영역 `eat`(먹는 버릇 — 성향 질문·음식 질문에만, 건강 질문 제외)와
조건 `seat`·`many`(지지의 세 단계)·`season`(월지의 계절)·`lean`(편·정 계열 쏠림)·`anyclash` 를
더했다.
두 사람 사이의 결은 `pair_bank` 가 맡는다.

5차(2026-12-01, 같은 문서 §14 — 전화 상담 대조): 조건 `group:<군>:single`(표면 글자 딱 하나 —
"없으면 고민도 없고, 한 글자 있으면 괴롭다")과 `luck:<군>`(기준일의 대운·세운에 그 십성군이 있음 —
"왜 지금 그 마음이 드는가")을 더했다. `luck:` 은 호출자가 기준일을 넘길 때만 성립한다.

8차(2026-12-03, doc/v2_2/EXTERNAL_TEXT_GAP_CHOI_SERIES_20261203.md §6-2 — 영상 약 101편 대조):
조건 `daymonth:<same|gen|ctrl>`(일지 십성군과 월지 십성군의 관계 — 되고 싶은 모습과 실제 행동),
`yeargod:`(연지 본기 십성), `ganyeo:<오행|many>`(엔진의 간여지동 판정 기둥), `stage:<구간>`
(일주 12운성의 구간), `hourband:<밤|새벽|낮|저녁>`(시지), `luckel:<오행>`(기준일 대운·세운 글자의
오행 — 없는 오행이 운으로 올 때), `yongkind:<억부|조후|통관|종>`(엔진이 고른 용신 모델의 갈래),
`onlyhour:<군>`(그 십성군이 시주에만 있음)을 더했다. 모두 엔진 값만 읽는다.
문구 단계에서 `luckrole:<용신|희신|기신|구신|한신>`(기준일 대운·세운 글자의 오행이 엔진의 용희기구한
역할 배정에서 그 역할 — 용신 종류별 체감·액땜)과 `luckclash`(기준일 대운·세운 지지가 일지를 충)를
더했다. 셋 다 `luck:` 과 같은 '지금 운' 줄이라 '지금·요즘'으로 때를 밝히고 오늘의 운세에 쓰지
않는다.
같은 회차 후속(2026-12-03 데굴님 "그래 만들어"): 조건 `bingjon`(병존 — 같은 천간 또는 같은 지지가
바로 옆 기둥에 붙어 있음, 떨어져 있으면 아니다), `bingjon:<글자>`(그 글자의 병존),
`bingjon:day`(일지가 낀 지지 병존 — 월지·일지 또는 일지·시지)를 더했다. 만세력 핵심의 판정
(`stem_duplication`·`branch_duplication`, 연-월·월-일·일-시 인접 쌍)을 그대로 읽는다. 일주 하나로
정해지지 않아 오늘의 운세(daily)에는 쓰지 않는다.
같은 날 후속(데굴님 "의외로 흔해. 함부로 판단하지마. 우린 모든 명식과 운 조합에 대해 대응해야할
의무가 있어."): 조건 `samjon`(삼존 — 같은 글자가 세 기둥 이상 연달아 붙음, 원문 '병존에 곱하기 3')과
`samjon:day`(월지·일지·시지가 같은 글자 — 원문 '일지를 가운데 두고 양쪽으로 병존일 때 가장
심하다')를 더했다. 같은 글자의 인접 쌍 둘이 가운데 기둥을 함께 쓰면 삼존이다. 삼존 명식에서는
`bingjon`·`bingjon:<글자>` 도 함께 성립한다(삼존 안에 병존 쌍이 들어 있으므로).

같은 날 검수(doc/v2_2/series8_20261203/AUDIT_20261203.md — 데굴님 "그래 모두 진행해"): 문장은 원문과
같은데 원문이 말한 자리·정도와 조건이 달랐던 줄을 원문 조건대로 좁히는 조건을 더했다.
- `monthbranch:<지지>`·`daybranch:<지지>` — 월지만·일지만. `branch:` 은 일지·월지(또는 둘 이상)라,
  "월지의 지지 동물로 보라"고 한 직업 강의 줄과 "일주 지지로 보라"고 한 강의 줄이 서로의 자리에도
  나갔다. 띠 강의는 "일주 동물로 봐도 어느 정도 맞다"고 해 `daybranch:` 로 둔다.
- `side:verystrong`·`side:veryweak` — 엔진 강약 등급의 양 끝(태신강·태신약). 원문 "너무 신강·너무
  신약, 중간 분들 아니고 양 끝".
- `even:perfect` — 오행이 고르고(`even`) 정 계열 십성이 대부분(`lean:정`)이며 지지충·천간충과
  흉살(괴강·백호·양인·고신·과숙)이 없는 명식. 원문 "너무 완전한 사주".
- `sinsal:<이름>:many` — 그 신살이 두 기둥 이상에 있음. 원문 "현침으로 도배"·"귀문 두 개 이상".
- `hwagae:<open|sealed>` — 辰戌丑未 글자가 삼합 짝(辰-申子·戌-寅午·丑-巳酉·未-亥卯)을 원국에서
  만났는가. 원문 "삼합을 만난 화개는 쓸 수 있는 재능이고 못 만난 화개는 봉인된 화개"(엔진
  `sinsal:화개살` 은 연지·일지 삼합 기준이라 대개 짝을 이미 만난 쪽이다).
- `bothgod:<month|hour>:<군>` — 그 기둥의 천간·지지 본기가 모두 그 십성군. 원문 "위아래 다 식상".
- `lucktwin`·`lucktwin:<글자>`·`lucktwin:deep` — 기준일 대운·세운에 일간·일지와 같은 글자가
  들어옴(원문 계열 자료 "운에서 내 일간 또는 일지와 같은 글자가 들어오면 병존과 비슷한 경향") /
  원국 병존 글자가 운에서 또 들어옴(데굴님 승인 — 일간·일지 + 원국 병존 글자, 월운·일운 제외).
  `lucktwin:<글자>` 가 성립하면 그 글자의 `bingjon:<글자>` 줄을 '지금 운' 조건으로 함께 고른다.
  삼존이라 부르지 않고 길흉·점수는 건드리지 않는다.
또 `luck:<군>` 과 `luckrole:<역할>` 이 한 줄에 함께 있으면 '그 군의 오행이 그 역할'일 때만 성립한다
(따로 판정하면 재성 운이 왔고 다른 글자가 기신일 때도 '재성이 좋지 않게 들어와'가 나갔다).
`yongkind:`·`luckrole:` 은 출생시간 미상으로 용희신이 미확정이면 성립하지 않고, 사용자가 확정한
용신이 있으면 그 역할표를 쓴다.

10차(2026-12-10, doc/v2_2/EXTERNAL_TEXT_GAP_CHOI_SERIES_20261203.md §15 — 십성 속칭 '○○남·○○녀'
대조):
- `sex:<남|여>` — 명식 주인의 성별(입력 요약 값). 십성이 가리키는 사람이 성별로 달라지는 줄
  (여성의 관성 = 남편, 남성의 재성 = 아내, 여성의 식상 = 자녀)에만 쓴다. 체면·눈치·기다림 같은 성향
  줄에는 붙이지 않는다(성별 성향 일반화 금지 — 명식 근거로만). 성별 미상이면 성립하지 않는다.
- `hiddenroot` — 일지 지장간에 일간과 같은 글자가 있고 일간을 생하는 글자도 함께 있으며, 일지의
  오행은 일간과 다른 일주(癸丑·辛丑·丁未·丙寅·壬申·戊寅 — 원문 "사실상의 간여지동"). 지장간 표
  (`constants.hidden_stems_for`)만 읽는다. 간여지동 기둥(`ganyeo:`)과 겹치지 않는다.
곁들임 블록에는 `focus_when`(질문이 콕 집어 부른 십성군 상태 — '무관녀'의 `group:관성:absent`)을
더해, 그 조건이 든 줄을 가장 먼저 고르게 했다.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date
from functools import cache
from pathlib import Path

from saju_manse_core.calendar.sexagenary_cycle import year_ganzi
from saju_shared_types.constants import (
    BRANCH_CLASHES,
    BRANCH_ELEMENT,
    GENERATES,
    STEM_ELEMENT,
    hidden_stems_for,
    main_hidden_stem,
    ten_god,
)
from saju_shared_types.enums import Branch, Stem
from saju_shared_types.manse_result import ManseV2Result
from saju_shared_types.structure import StructuralInteraction

from . import period_v2_config
from . import scene_vocab as _sv
from .ipchun_boundary import sewoon_year_of_day
from .notation import canonical_sinsal_name, yinyang_ko

_INTERP_DIR = Path(__file__).resolve().parents[3] / "dictionaries" / "interpretations"

#: 생활 영역 태그(전체 규격 — 사전 lint 가 이 집합만 허용한다).
TOPICS: tuple[str, ...] = (
    "self", "money", "work", "love", "family", "rest", "fight", "study", "spend", "talk", "luck",
    "intimacy", "eat",
)
#: 줄 종류 — 직설 장면·놀림·대하는 법·권하는 행동.
KINDS: tuple[str, ...] = ("scene", "tease", "treat", "advice")
_KIND_KO: dict[str, str] = {
    "scene": "직설", "tease": "놀림", "treat": "대하는 법", "advice": "권하는 행동",
}
#: 미성년 세션에 내지 않는 영역.
MINOR_BLOCKED_TOPIC = "intimacy"
#: 곁들임 블록 한 번에 싣는 줄 수 상한 — 놀림 / 그 밖(직설·대하는 법·권하는 행동) / 나란히 보기.
MAX_ASIDE_TEASES = 4
MAX_ASIDE_OTHERS = 4
MAX_ASIDE_CONTRASTS = 1
#: 나란히 보기 한 상황에서 싣는 반응 수 상한 — 이 명식의 반응은 모두 싣고, 견줄 다른 반응으로
#: 채운다(12지지처럼 반응이 많은 상황이 블록을 덮지 않게 한다).
MAX_CONTRAST_REACTIONS = 5
#: 한 대상(같은 when)에서 한 번에 고르는 줄 수 상한 — 한 대상이 블록을 다 차지하지 않게 한다.
MAX_PER_SUBJECT = 2

_STEMS = "甲乙丙丁戊己庚辛壬癸"
_BRANCHES = "子丑寅卯辰巳午未申酉戌亥"
_GROUPS = ("비겁", "식상", "재성", "관성", "인성")
_GODS = ("비견", "겁재", "식신", "상관", "편재", "정재", "편관", "정관", "편인", "정인")
_GROUP_OF: dict[str, str] = {
    "비견": "비겁", "겁재": "비겁", "식신": "식상", "상관": "식상", "편재": "재성",
    "정재": "재성", "편관": "관성", "정관": "관성", "편인": "인성", "정인": "인성",
}
#: 천간충 네 쌍(天干四沖) — 엔진의 용신 작동 판정(`yongsin/candidates._STEM_CLASH_PAIRS`)과 같은 표.
_STEM_CLASH_PAIRS: frozenset[frozenset[str]] = frozenset(
    frozenset(p) for p in ("甲庚", "乙辛", "丙壬", "丁癸")
)
#: 삼합의 왕지 → 나머지 두 글자(생지·묘지).
_TRIAD_OF_WANG: dict[str, tuple[str, str]] = {
    "子": ("申", "辰"), "午": ("寅", "戌"), "卯": ("亥", "未"), "酉": ("巳", "丑"),
}
_COMBINE_TYPES = frozenset({"six_combination", "half_harmony", "three_harmony", "stem_combination"})
#: `hapmany` 기준 — 원국에 성립한 합(육합·반합·삼합·천간합)이 이 수 이상.
HAP_MANY_MIN = 3
#: 지지의 세 단계(2026-12-01 4차) — 일을 벌이는 글자(생지)·가운데서 받는 글자(왕지)·매듭짓는
#: 글자(고지). 형(刑) 판정과 별개로 글자의 있고 없음만 센다.
_PHASE_BRANCHES: dict[str, str] = {"생지": "寅申巳亥", "왕지": "子午卯酉", "고지": "辰戌丑未"}
#: `many:` 기준 — 원국 지지 가운데 같은 단계 글자가 이 수 이상(중복 포함).
PHASE_MANY_MIN = 3
#: 辰戌丑未 → 삼합 짝(`hwagae:` — 원문 "진술축미 중 한 글자가 있고 이 글자와 삼합을 이루는 글자가
#: 같이 있으면 화개살").
_HWAGAE_PARTNERS: dict[str, str] = {"辰": "申子", "戌": "寅午", "丑": "巳酉", "未": "亥卯"}
#: 강약 등급의 양 끝(`side:verystrong`·`side:veryweak`).
_VERY_BANDS: dict[str, str] = {"verystrong": "태신강", "veryweak": "태신약"}
#: `even:perfect` 에서 없어야 하는 흉살(원문 "과숙살, 고신살, 백호대살, 양인살, 괴강살 …
#: 하나도 없고").
_HARSH_SINSAL: frozenset[str] = frozenset({"괴강", "백호", "양인", "고신살", "과숙살"})
#: `sinsal:<이름>:many` 기준 — 그 신살이 걸린 기둥 수.
SINSAL_MANY_MIN = 2
#: 월지 → 태어난 계절.
_SEASON_BRANCHES: dict[str, str] = {
    "봄": "寅卯辰", "여름": "巳午未", "가을": "申酉戌", "겨울": "亥子丑",
}
#: `lean:` 의 두 갈래 — 편 계열(치우친 쪽)·정 계열(반듯한 쪽) 십성.
_LEAN_GODS: dict[str, frozenset[str]] = {
    "편": frozenset({"편인", "편관", "편재", "겁재", "상관"}),
    "정": frozenset({"정인", "정관", "정재", "비견", "식신"}),
}
#: `lean:` 기준 — 일간을 뺀 드러난 십성(천간 3 + 지지 본기 4 = 7개, 시주 미상이면 5개) 가운데 한
#: 갈래가 이 수 이상. 2026-12-01 데굴님 승인 기준(7개 중 5개 · 5개 중 4개).
LEAN_MIN_FULL = 5
LEAN_MIN_NO_HOUR = 4
#: 십성군의 상생 순서 — 이웃한 두 군은 생(生), 한 칸 건넌 두 군은 극(剋) 관계다(`daymonth:`).
_GROUP_CYCLE: tuple[str, ...] = ("비겁", "식상", "재성", "관성", "인성")
#: 12운성 → 구간(`stage:`). 값은 `dictionaries/common/twelve_unseong_groups.json` 의 `group` 과
#: 같아야 한다(테스트가 사전과 대조한다). 화면 문장에서는
#: 자라는 때·한창때·노련한 때·씨앗인 때로 쓴다.
STAGE_GROUP: dict[str, str] = {
    "장생": "성장기", "목욕": "성장기", "관대": "성장기",
    "건록": "왕성기", "제왕": "왕성기", "쇠": "왕성기",
    "병": "쇠퇴기", "사": "쇠퇴기", "묘": "쇠퇴기",
    "절": "재생기", "태": "재생기", "양": "재생기",
}
#: 시지 → 태어난 시간대(`hourband:`). 시주 미상이면 성립하지 않는다.
_HOUR_BANDS: dict[str, str] = {"밤": "亥子丑", "새벽": "寅卯辰", "낮": "巳午未", "저녁": "申酉戌"}
#: 엔진이 고른 용신 모델(`yongsin_analysis.final.selected_model`) → 용신을 잡은 방식(`yongkind:`).
#: 격국 상신·병약 모델은 네 갈래 어디에도 넣지 않는다(문구 없음 — 억지로 맞추지 않는다).
_YONG_KIND_OF_MODEL: dict[str, str] = {
    "support_day_master": "억부", "eokbu_normal": "억부", "output_as_yongsin": "억부",
    "resource_as_yongsin": "억부", "officer_controls_peer": "억부",
    "wealth_breaks_resource": "억부", "resource_curbs_output": "억부",
    "johu": "조후",
    "bridge_tonggwan": "통관",
    "follow_structure": "종", "dominant_one_element": "종", "transformation_structure": "종",
}
#: 엔진 구조 분석의 간여지동 판정 이름.
_GANYEO_TYPES = frozenset({"gan_yeo_ji_dong", "ganyeojidong"})
#: 만세력 핵심의 병존 판정 이름(인접 기둥의 같은 천간 / 같은 지지).
_BINGJON_TYPES = frozenset({"stem_duplication", "branch_duplication"})
#: `yinyang:` 기준 — 드러난 글자 가운데 한쪽 음양이 이 비율 이상(8글자면 6개, 시주 미상 6글자면
#: 5개).
YINYANG_LEAN_RATIO = 0.75

_ATOM_PATTERNS: tuple[str, ...] = (
    rf"stem:[{_STEMS}]",
    rf"branch:[{_BRANCHES}]",
    rf"ilju:[{_STEMS}][{_BRANCHES}]",
    rf"(daybranch|monthbranch):[{_BRANCHES}]",
    rf"group:({'|'.join(_GROUPS)}):(excess|absent|single)",
    rf"luck:({'|'.join(_GROUPS)})",
    rf"god:({'|'.join(_GODS)})",
    rf"(daygod|monthgod|hourgod|yeargod):({'|'.join((*_GROUPS, *_GODS))})",
    r"daymonth:(same|gen|ctrl)",
    r"ganyeo:([木火土金水]|many)",
    r"stage:(성장기|왕성기|쇠퇴기|재생기)",
    r"hourband:(밤|새벽|낮|저녁)",
    r"luckel:[木火土金水]",
    r"yongkind:(억부|조후|통관|종)",
    r"luckrole:(용신|희신|기신|구신|한신)",
    r"luckclash",
    rf"bingjon(:([{_STEMS}{_BRANCHES}]|day))?",
    r"samjon(:day)?",
    rf"lucktwin(:([{_STEMS}{_BRANCHES}]|deep))?",
    rf"bothgod:(month|hour):({'|'.join(_GROUPS)})",
    r"hwagae:(open|sealed)",
    rf"onlyhour:({'|'.join(_GROUPS)})",
    r"element:[木火土金水]:(excess|absent)",
    rf"elgroup:[木火土金水]:({'|'.join(_GROUPS)})",
    r"polarity:(양|음)",
    r"side:(weak|strong|veryweak|verystrong)",
    r"yinyang:(양|음)",
    r"inout:(yin_yang|yang_yin)",
    rf"(clash|wonjin|gwimun):[{_BRANCHES}]{{2}}",
    r"anyclash",
    r"stemclash",
    r"punish(:인사신|:자묘)?",
    rf"stemhap:[{_STEMS}]{{2}}",
    r"harmony:full",
    r"want:[子午卯酉]",
    r"hapmany",
    r"sinsal:[가-힣]+(:many)?",
    r"void:(year|month|hour)",
    r"even(:perfect)?",
    r"pillarflow(:split)?",
    r"seat:(생지|왕지|고지)",
    r"many:(생지|왕지|고지)",
    r"season:(봄|여름|가을|겨울)",
    r"lean:(편|정)",
    r"sex:(남|여)",
    r"hiddenroot",
)
#: `when` 문법 — 조건 낱개를 '+' 로 이으면 모두 성립해야 한다. 말맛 사전과 나란히 보기가 같이 쓴다.
WHEN_RE = re.compile(rf"^({'|'.join(_ATOM_PATTERNS)})(\+({'|'.join(_ATOM_PATTERNS)}))*$")


@dataclass(frozen=True)
class ChartFacts:
    """`when` 판정에 쓰는 명식 사실 — 엔진 판정 값과 글자의 있고 없음만 담는다."""

    day_stem: str
    ilju: str
    branches: tuple[str, ...]  # 연·월·일·시 지지(시주 미상이면 3개)
    day_branch: str
    month_branch: str
    hour_known: bool
    polarity: str
    side: str | None
    day_element: str
    counts: dict[str, int]  # 십성군 가시 글자 수
    visible: tuple[tuple[str, str], ...]  # (자리, 십성)
    day_god: str
    month_god: str
    hour_gods: tuple[str, ...]
    excess_elements: frozenset[str]
    absent_elements: frozenset[str]
    sinsal: frozenset[str]
    void: frozenset[str]
    clash_pairs: frozenset[frozenset[str]]
    stem_clash: bool
    punish_sets: tuple[frozenset[str], ...]
    full_harmony: bool
    combine_count: int
    yinyang_lean: str | None
    inout: str | None
    even: bool
    lean: str | None = None  # 편 계열·정 계열 쏠림('편'/'정')
    #: 원국 천간합(엔진 판정 `stem_combination`)의 두 글자 묶음 — `stemhap:<두 글자>` 조건의 사실.
    stem_combines: frozenset[frozenset[str]] = frozenset()
    #: 기준일의 대운·세운(천간·지지 본기)에 든 십성군 — 호출자가 기준일을 넘기지 않으면 빈 집합.
    luck_groups: frozenset[str] = frozenset()
    #: 기준일의 대운·세운 글자(천간·지지)의 오행 — `luckel:<오행>` 조건의 사실(같은 자리).
    luck_elements: frozenset[str] = frozenset()
    year_god: str = ""  # 연지 본기 십성(`yeargod:`)
    hour_branch: str = ""  # 시지(시주 미상이면 빈 문자열 — `hourband:`)
    day_stage: str = ""  # 일주 12운성(엔진 값 — `stage:`)
    #: 엔진이 간여지동으로 판정한 기둥의 오행(기둥마다 하나 — `ganyeo:`).
    ganyeo_elements: tuple[str, ...] = ()
    yong_kind: str | None = None  # 용신을 잡은 방식(`yongkind:` — 억부·조후·통관·종)
    #: 오행 → 용희기구한 역할(엔진 `yongsin_analysis.final`) — `luckrole:` 조건의 사실.
    element_roles: tuple[tuple[str, str], ...] = ()
    #: 기준일의 대운·세운 지지 — `luckclash` 조건의 사실(기준일이 없으면 빈 집합).
    luck_branches: frozenset[str] = frozenset()
    #: 병존 글자 — 만세력 핵심이 판정한 인접 기둥의 같은 천간·같은 지지(`bingjon:<글자>`).
    bingjon_chars: frozenset[str] = frozenset()
    #: 일지가 낀 지지 병존(월지·일지 또는 일지·시지)이 있음(`bingjon:day`).
    bingjon_day: bool = False
    #: 같은 글자가 세 기둥 이상 연달아 붙은 삼존이 있음(`samjon`).
    samjon: bool = False
    #: 월지·일지·시지가 같은 글자 — 일지를 가운데 둔 지지 삼존(`samjon:day`).
    samjon_day: bool = False
    #: 엔진 강약 등급(시주 미상으로 미확정이면 None) — `side:verystrong`·`side:veryweak`.
    strength_band: str | None = None
    #: 신살 → 걸린 기둥 수(`sinsal:<이름>:many`).
    sinsal_counts: tuple[tuple[str, int], ...] = ()
    #: 너무 완전한 명식(`even:perfect`).
    even_perfect: bool = False
    #: 기준일의 대운·세운 천간·지지(`lucktwin`) — 기준일이 없으면 빈 집합.
    luck_glyphs: frozenset[str] = frozenset()
    #: 명식 주인의 성별('남'·'여', 미상이면 None) — `sex:` 조건의 사실.
    sex: str | None = None
    #: 일지 지장간에 일간과 같은 글자와 일간을 생하는 글자가 함께 있고 일지 오행은 일간과 다름
    #: (`hiddenroot`).
    hidden_root: bool = False

    @property
    def twin_glyphs(self) -> frozenset[str]:
        """운에서 온 일간·일지와 같은 글자(`lucktwin:<글자>`)."""
        return self.luck_glyphs & {self.day_stem, self.day_branch}


def _samjon_centers(twins: list[StructuralInteraction]) -> frozenset[tuple[str, str]]:
    """같은 글자의 인접 쌍 둘이 가운데 기둥을 함께 쓰는 삼존을 찾는다.

    만세력 핵심은 병존을 인접 쌍(연-월·월-일·일-시)으로만 적는다. 같은 관계 종류·같은 글자의
    쌍 둘이 한 기둥을 함께 쓰면 그 기둥을 가운데 둔 세 기둥 연속이다.

    Returns:
        (관계 종류, 가운데 기둥) 묶음.
        예: ``("branch_duplication", "day")`` 는 월지·일지·시지 삼존.
    """
    seen: dict[tuple[str, str], list[frozenset[str]]] = {}
    for a in twins:
        seen.setdefault((a.relation_type, str(a.members[0])), []).append(frozenset(a.positions))
    centers: set[tuple[str, str]] = set()
    for (rel, _glyph), pairs in seen.items():
        for i, x in enumerate(pairs):
            for y in pairs[i + 1:]:
                shared = x & y
                if len(shared) == 1:
                    centers.add((rel, next(iter(shared))))
    return frozenset(centers)


def current_luck_groups(result: ManseV2Result | None, today: date | None) -> frozenset[str]:
    """기준일의 대운·세운에 든 십성군(천간 + 지지 본기) — `luck:<군>` 조건의 사실.

    대운은 `daewoon_table` 에서 기준일이 드는 줄의 십성(엔진 값)을 읽고, 세운은 입춘 기준 연도
    (`sewoon_year_of_day`)의 간지를 달력 계산으로 얻어 일간 기준 십성으로 옮긴다. 월운·일운은 보지
    않는다 — 고민이 드는 까닭을 말하는 층이라 10년·1년의 판만 본다.

    Args:
        result: 만세력 계산 결과(원국이 없으면 빈 집합).
        today: 기준일(없으면 빈 집합 — `luck:` 조건은 성립하지 않는다).
    """
    if result is None or today is None or result.pillars is None:
        return frozenset()
    gods: list[str] = []
    if result.luck_cycles is not None:
        for d in result.luck_cycles.daewoon_table:
            if d.approx_start_date <= today < d.approx_end_date:
                gods += [d.stem_ten_god, d.branch_ten_god]
                break
    try:
        day_master = Stem(result.pillars.day.stem)
        stem, branch = year_ganzi(sewoon_year_of_day(today))
        gods.append(_luck_ten_god(day_master, stem))
        gods.append(_luck_ten_god(day_master, main_hidden_stem(branch)))
    except (ValueError, KeyError):  # 달력·글자 변환 실패 — 세운 없이 대운만 본다
        pass
    return frozenset(g for g in (_GROUP_OF.get(str(x)) for x in gods) if g)


def current_luck_elements(result: ManseV2Result | None, today: date | None) -> frozenset[str]:
    """기준일의 대운·세운 글자(천간·지지)의 오행 — `luckel:<오행>` 조건의 사실.

    `current_luck_groups` 와 같은 자리(대운은 기준일이 드는 줄, 세운은 입춘 기준 연도)를 본다.
    지지는 본기 오행으로 센다. 원국·기준일이 없으면 빈 집합.
    """
    if result is None or today is None or result.pillars is None:
        return frozenset()
    glyphs: list[Stem] = []
    try:
        if result.luck_cycles is not None:
            for d in result.luck_cycles.daewoon_table:
                if d.approx_start_date <= today < d.approx_end_date:
                    glyphs += [Stem(d.stem), main_hidden_stem(Branch(d.branch))]
                    break
        stem, branch = year_ganzi(sewoon_year_of_day(today))
        glyphs += [stem, main_hidden_stem(branch)]
    except (ValueError, KeyError):  # 글자 변환 실패 — 모은 데까지만 쓴다
        pass
    return frozenset(str(STEM_ELEMENT[g].value) for g in glyphs)


def current_luck_branches(result: ManseV2Result | None, today: date | None) -> frozenset[str]:
    """기준일의 대운·세운 지지 — `luckclash` 조건의 사실(`current_luck_groups` 와 같은 자리)."""
    if result is None or today is None or result.pillars is None:
        return frozenset()
    out: list[str] = []
    try:
        if result.luck_cycles is not None:
            for d in result.luck_cycles.daewoon_table:
                if d.approx_start_date <= today < d.approx_end_date:
                    out.append(str(Branch(d.branch).value))
                    break
        _stem, branch = year_ganzi(sewoon_year_of_day(today))
        out.append(str(branch.value))
    except (ValueError, KeyError):  # 글자 변환 실패 — 모은 데까지만 쓴다
        pass
    return frozenset(out)


def current_luck_glyphs(result: ManseV2Result | None, today: date | None) -> frozenset[str]:
    """기준일의 대운·세운 천간·지지 — `lucktwin` 조건의 사실(`current_luck_groups` 와 같은 자리)."""
    if result is None or today is None or result.pillars is None:
        return frozenset()
    out: list[str] = []
    try:
        if result.luck_cycles is not None:
            for d in result.luck_cycles.daewoon_table:
                if d.approx_start_date <= today < d.approx_end_date:
                    out += [str(Stem(d.stem).value), str(Branch(d.branch).value)]
                    break
        stem, branch = year_ganzi(sewoon_year_of_day(today))
        out += [str(stem.value), str(branch.value)]
    except (ValueError, KeyError):  # 글자 변환 실패 — 모은 데까지만 쓴다
        pass
    return frozenset(out)


#: 엔진 용신 결과의 역할 키 → 조건 표기.
_ROLE_KEYS: tuple[tuple[str, str], ...] = (
    ("yongsin", "용신"), ("heesin", "희신"), ("gisin", "기신"), ("gusin", "구신"),
    ("hansin", "한신"),
)


def _luck_ten_god(day_master: Stem, target: Stem) -> str:
    """일간 기준 십성 이름 — 같은 글자는 비견."""
    return "비견" if day_master == target else str(ten_god(day_master, target).value)


def chart_facts(
    result: ManseV2Result, *, luck_groups: frozenset[str] = frozenset(),
    luck_elements: frozenset[str] = frozenset(),
    luck_branches: frozenset[str] = frozenset(),
    luck_glyphs: frozenset[str] = frozenset(),
    role_override: dict[str, str] | None = None,
) -> ChartFacts | None:
    """명식에서 `when` 판정용 사실을 모은다 — 원국이 없으면 None.

    Args:
        result: 만세력 계산 결과.
        luck_groups: 기준일의 대운·세운에 든 십성군(`current_luck_groups`) — 넘기지 않으면
            `luck:` 조건은 모두 불성립이다.
        luck_elements: 기준일의 대운·세운 글자의 오행(`current_luck_elements`) — 넘기지 않으면
            `luckel:`·`luckrole:` 조건은 모두 불성립이다.
        luck_branches: 기준일의 대운·세운 지지(`current_luck_branches`) — 넘기지 않으면
            `luckclash` 는 불성립이다.
        luck_glyphs: 기준일의 대운·세운 천간·지지(`current_luck_glyphs`) — 넘기지 않으면
            `lucktwin` 조건은 모두 불성립이다.
        role_override: 사용자가 확정한 용신의 {오행: 역할}(`fetch_confirmed_yongsin_override`) —
            있으면 `luckrole:` 이 이 표를 쓰고, 엔진 역할표와 다르면 `yongkind:` 는 성립하지 않는다
            (용신을 잡은 방식은 엔진 모델의 값이라 확정 용신에는 없다).
    """
    from .love_type import group_visible_counts  # 지역 import — 순환 의존 회피

    pillars = result.pillars
    if pillars is None:
        return None
    pils = [
        (name, getattr(pillars, name, None)) for name in ("year", "month", "day", "hour")
    ]
    present = [(name, p) for name, p in pils if p is not None]
    hour = pillars.hour
    excess, absent = _sv._element_states(result)
    interactions = (
        list(result.structure_analysis.interactions) if result.structure_analysis else []
    )
    stems = [p.stem for _n, p in present]
    stem_clash = any(
        frozenset({a, b}) in _STEM_CLASH_PAIRS for a, b in zip(stems, stems[1:], strict=False)
    )
    # 기둥의 음양 값은 한자('陰'·'陽')로 온다 — 조건 표기('음'·'양')로 옮겨서 센다. 2026-12-02
    # 이전에는 한자 그대로 한글과 견줘 `yinyang:`·`inout:` 조건이 실제 명식에서 한 번도
    # 성립하지 않았다(테스트가 사실 값을 직접 바꿔 넣어 드러나지 않았다).
    marks = [
        yinyang_ko(yy)
        for _n, p in present for yy in (p.stem_yinyang, p.branch_yinyang)
    ]
    lean: str | None = None
    for side in ("양", "음"):
        if marks and sum(1 for m in marks if m == side) / len(marks) >= YINYANG_LEAN_RATIO:
            lean = side
    polarity = _sv._polarity(pillars.day.stem)
    outer = [
        yinyang_ko(yy) for name, p in present if name in ("year", "month")
        for yy in (p.stem_yinyang, p.branch_yinyang)
    ]
    other = "음" if polarity == "양" else "양"
    inout: str | None = None
    if len(outer) == 4 and sum(1 for m in outer if m == other) >= 3:
        inout = "yin_yang" if polarity == "음" else "yang_yin"
    visible = tuple(_sv._visible_ten_gods(result))
    lean_min = LEAN_MIN_FULL if hour is not None else LEAN_MIN_NO_HOUR
    god_lean: str | None = None
    for side, gods in _LEAN_GODS.items():
        if sum(1 for _pos, tg in visible if tg in gods) >= lean_min:
            god_lean = side
    force = result.force_analysis
    even = bool(
        hour is not None and force is not None and force.strength.has_all_elements and not excess
    )
    amplifiers = list(result.structure_analysis.amplifiers) if result.structure_analysis else []
    by_name = dict(present)
    ganyeo = tuple(
        by_name[pos].stem_element
        for a in amplifiers if a.relation_type in _GANYEO_TYPES
        for pos in a.positions[:1] if pos in by_name
    )
    # 용신 최종값은 dict 로 온다(`AggregatedYongsinResult.final`) — 속성으로 읽으면 늘 비어
    # `yongkind:` 조건이 한 번도 성립하지 않는다(2026-12-03 무작위 300명식 측정에서 0건으로 확인).
    final = result.yongsin_analysis.final if result.yongsin_analysis is not None else None
    model = str((final or {}).get("selected_model") or "") if isinstance(final, dict) else ""
    # 병약 모델은 'disease_remedy:<파격>' 꼴 — 갈래 표에 없어 어느 쪽에도 넣지 않는다.
    roles = tuple(
        (str(final[key]), ko) for key, ko in _ROLE_KEYS
        if isinstance(final, dict) and final.get(key)
    )
    yong_kind = _YONG_KIND_OF_MODEL.get(model)
    if role_override:
        if dict(roles) != role_override:
            yong_kind = None
        roles = tuple(role_override.items())
    # 출생시간 미상으로 용희신이 미확정이면 역할 조건을 세우지 않는다(12시진 후보마다 달라진다).
    hu = result.hour_unknown
    if hu is not None and hu.is_unconfirmed("useful_gods"):
        roles, yong_kind = (), None
    sinsal_counts = _sinsal_palace_counts(result)
    harsh = {n for n, _c in sinsal_counts} & {canonical_sinsal_name(n) for n in _HARSH_SINSAL}
    # 병존 — 만세력 핵심의 인접 쌍 판정(연-월·월-일·일-시)만 읽는다. 떨어진 같은 글자는 넣지 않는다.
    twins = [a for a in amplifiers if a.relation_type in _BINGJON_TYPES and a.members]
    triples = _samjon_centers(twins)
    return ChartFacts(
        day_stem=pillars.day.stem,
        ilju=pillars.day.ganji,
        branches=tuple(p.branch for _n, p in present),
        day_branch=pillars.day.branch,
        month_branch=pillars.month.branch if pillars.month is not None else "",
        hour_known=hour is not None,
        polarity=polarity,
        side=_sv._strength_side(result),
        day_element=pillars.day.stem_element,
        counts=dict(group_visible_counts(result)),
        visible=visible,
        day_god=pillars.day.branch_main_ten_god or "",
        month_god=(pillars.month.branch_main_ten_god or "") if pillars.month is not None else "",
        hour_gods=tuple(
            g for g in ((hour.stem_ten_god, hour.branch_main_ten_god) if hour else ()) if g
        ),
        excess_elements=frozenset(excess),
        absent_elements=frozenset(absent),
        sinsal=frozenset(_sv._sinsal_names(result)),
        void=frozenset(name for name, p in present if name != "day" and p.gongmang_hit),
        clash_pairs=frozenset(
            frozenset(i.members) for i in interactions
            if i.relation_type == "clash" and len(i.members) == 2
        ),
        stem_clash=stem_clash,
        punish_sets=tuple(
            frozenset(i.members) for i in interactions if i.relation_type == "punishment"
        ),
        full_harmony=any(i.relation_type == "three_harmony" for i in interactions),
        combine_count=sum(1 for i in interactions if i.relation_type in _COMBINE_TYPES),
        yinyang_lean=lean,
        inout=inout,
        even=even,
        lean=god_lean,
        stem_combines=frozenset(
            frozenset(i.members) for i in interactions
            if i.relation_type == "stem_combination" and len(set(i.members)) == 2  # noqa: PLR2004
        ),
        luck_groups=luck_groups,
        luck_elements=luck_elements,
        year_god=(pillars.year.branch_main_ten_god or "") if pillars.year is not None else "",
        hour_branch=hour.branch if hour is not None else "",
        day_stage=pillars.day.twelve_unseong or "",
        ganyeo_elements=ganyeo,
        yong_kind=yong_kind,
        element_roles=roles,
        luck_branches=luck_branches,
        bingjon_chars=frozenset(str(a.members[0]) for a in twins),
        bingjon_day=any(
            a.relation_type == "branch_duplication" and "day" in a.positions for a in twins
        ),
        samjon=bool(triples),
        samjon_day=("branch_duplication", "day") in triples,
        strength_band=_strength_band(result),
        sinsal_counts=sinsal_counts,
        even_perfect=bool(
            even and god_lean == "정" and not stem_clash and not harsh
            and not any(i.relation_type == "clash" for i in interactions)
        ),
        luck_glyphs=luck_glyphs,
        sex=chart_sex(result),
        hidden_root=_hidden_root(pillars.day.stem, pillars.day.branch),
    )


#: 입력 요약의 성별 값 → 조건 표기. 그 밖의 값(미상·빈 값)은 None.
_SEX_OF_GENDER: dict[str, str] = {"m": "남", "male": "남", "f": "여", "female": "여"}


def chart_sex(result: ManseV2Result | None) -> str | None:
    """명식 주인의 성별('남'·'여') — 입력 요약에 없거나 미상이면 None."""
    summary = getattr(result, "input_summary", None) or {}
    return _SEX_OF_GENDER.get(str(summary.get("gender") or "").strip().lower())


def _hidden_root(day_stem: str, day_branch: str) -> bool:
    """일지 지장간이 일간을 속에서 받치는 일주인가(`hiddenroot`).

    일지 지장간에 일간과 같은 글자가 있고, 일간을 생하는 오행의 글자도 함께 있으며, 일지의 오행이
    일간과 다를 때 참이다(오행이 같으면 간여지동이라 `ganyeo:` 가 맡는다). 60갑자에서 癸丑·辛丑·
    丁未·丙寅·壬申·戊寅 여섯이다.
    """
    try:
        stem, branch = Stem(day_stem), Branch(day_branch)
    except ValueError:
        return False
    element = STEM_ELEMENT[stem]
    if BRANCH_ELEMENT[branch] == element:
        return False
    hidden = [h for h, _kind, _weight in hidden_stems_for(branch)]
    return stem in hidden and any(GENERATES[STEM_ELEMENT[h]] == element for h in hidden)


def _strength_band(result: ManseV2Result) -> str | None:
    """엔진 강약 등급 — 출생시간 미상으로 미확정이면 None(`_sv._strength_side` 와 같은 기준)."""
    hu = result.hour_unknown
    if hu is not None and "strength_band" in hu.unconfirmed:
        return None
    force = result.force_analysis
    return force.strength.band if force is not None else None


def _sinsal_palace_counts(result: ManseV2Result) -> tuple[tuple[str, int], ...]:
    """신살 이름 → 걸린 기둥 수(화면에 보이는 원국 신살만, 이름은 엔진 표기 그대로)."""
    extras = result.traditional_extras
    if extras is None or extras.sinsal is None:
        return ()
    counts: dict[str, int] = {}
    for palace in ("year", "month", "day", "hour"):
        for name in set(extras.sinsal.by_pillar.get(palace, [])):
            counts[name] = counts.get(name, 0) + 1
    return tuple(counts.items())


def _god_matches(name: str, actual: str) -> bool:
    """`name` 이 십성 이름이면 같을 때, 십성군 이름이면 그 군에 속할 때."""
    return bool(actual) and (name == actual or _GROUP_OF.get(actual) == name)


def _atom_holds(atom: str, f: ChartFacts) -> bool:  # noqa: PLR0911, PLR0912 — 조건 종류별 분기
    """조건 낱개 1건의 성립 여부."""
    from .love_type import LOVE_TYPE_COUNT_THRESHOLD  # 지역 import

    kind, _, rest = atom.partition(":")
    if kind == "stem":
        return f.day_stem == rest
    if kind == "branch":
        return rest in (f.day_branch, f.month_branch) or f.branches.count(rest) >= 2
    if kind == "daybranch":
        return f.day_branch == rest
    if kind == "monthbranch":
        return f.month_branch == rest
    if kind == "ilju":
        return f.ilju == rest
    if kind == "group":
        name, state = rest.split(":")
        if state == "excess":
            return f.counts.get(name, 0) >= LOVE_TYPE_COUNT_THRESHOLD
        # 없음·한 글자는 시주를 알아야 말할 수 있다(시주에 그 군이 더 있을 수 있다).
        return f.hour_known and f.counts.get(name, 0) == (1 if state == "single" else 0)
    if kind == "luck":
        return rest in f.luck_groups
    if kind == "god":
        count = sum(1 for _pos, tg in f.visible if tg == rest)
        seated = any(
            pos in ("month_branch", "day_branch") and tg == rest for pos, tg in f.visible
        )
        return seated or count >= _sv.INDIVIDUAL_TEN_GOD_MIN_COUNT
    if kind == "daygod":
        return _god_matches(rest, f.day_god)
    if kind == "monthgod":
        return _god_matches(rest, f.month_god)
    if kind == "hourgod":
        return any(_god_matches(rest, g) for g in f.hour_gods)
    if kind == "yeargod":
        return _god_matches(rest, f.year_god)
    if kind == "daymonth":
        dg, mg = _GROUP_OF.get(f.day_god), _GROUP_OF.get(f.month_god)
        if not dg or not mg:
            return False
        gap = abs(_GROUP_CYCLE.index(dg) - _GROUP_CYCLE.index(mg))
        relation = "same" if gap == 0 else ("gen" if gap in (1, 4) else "ctrl")
        return relation == rest
    if kind == "ganyeo":
        if rest == "many":
            return len(f.ganyeo_elements) >= 2  # noqa: PLR2004 — 두 기둥 이상
        return rest in f.ganyeo_elements
    if kind == "stage":
        return STAGE_GROUP.get(f.day_stage) == rest
    if kind == "hourband":
        return bool(f.hour_branch) and f.hour_branch in _HOUR_BANDS[rest]
    if kind == "luckel":
        return rest in f.luck_elements
    if kind == "yongkind":
        return f.yong_kind == rest
    if kind == "luckrole":
        return any(role == rest and el in f.luck_elements for el, role in f.element_roles)
    if kind == "luckclash":
        return bool(f.day_branch) and any(
            frozenset({Branch(f.day_branch), Branch(b)}) in BRANCH_CLASHES for b in f.luck_branches
        )
    if kind == "bingjon":
        if not rest:
            return bool(f.bingjon_chars)
        if rest == "day":
            return f.bingjon_day
        return rest in f.bingjon_chars
    if kind == "samjon":
        return f.samjon_day if rest == "day" else f.samjon
    if kind == "lucktwin":
        if not rest:
            return bool(f.twin_glyphs)
        if rest == "deep":
            return bool(f.luck_glyphs & f.bingjon_chars)
        return rest in f.twin_glyphs
    if kind == "bothgod":
        pillar, group = rest.split(":")
        gods = {pos: tg for pos, tg in f.visible if pos.startswith(f"{pillar}_")}
        return all(
            _GROUP_OF.get(gods.get(f"{pillar}_{part}", "")) == group for part in ("stem", "branch")
        )
    if kind == "hwagae":
        found = [b for b in f.branches if b in _HWAGAE_PARTNERS]
        opened = [b for b in found if any(p in f.branches for p in _HWAGAE_PARTNERS[b])]
        return bool(opened) if rest == "open" else len(opened) < len(found)
    if kind == "onlyhour":
        spots = [pos for pos, tg in f.visible if _GROUP_OF.get(tg) == rest]
        return f.hour_known and bool(spots) and all(pos.startswith("hour_") for pos in spots)
    if kind == "element":
        name, state = rest.split(":")
        return name in (f.excess_elements if state == "excess" else f.absent_elements)
    if kind == "elgroup":
        element, group = rest.split(":")
        if f.day_element not in _sv._ELEMENTS or f.counts.get(group, 0) < 1:
            return False
        return _sv._group_element(f.day_element, group) == element
    if kind == "polarity":
        return f.polarity == rest
    if kind == "side":
        if rest in _VERY_BANDS:
            return f.strength_band == _VERY_BANDS[rest]
        return f.side == rest
    if kind == "yinyang":
        return f.yinyang_lean == rest
    if kind == "inout":
        return f.inout == rest
    if kind == "clash":
        return frozenset(rest) in f.clash_pairs
    if kind == "anyclash":
        return bool(f.clash_pairs)
    if kind in ("wonjin", "gwimun"):
        name = "원진" if kind == "wonjin" else "귀문관살"
        return name in f.sinsal and all(ch in f.branches for ch in rest)
    if kind == "stemclash":
        return f.stem_clash
    if kind == "punish":
        if rest == "인사신":
            return any(s <= frozenset("寅巳申") for s in f.punish_sets)
        if rest == "자묘":
            return any(s == frozenset("子卯") for s in f.punish_sets)
        return bool(f.punish_sets)
    if kind == "stemhap":
        return frozenset(rest) in f.stem_combines
    if kind == "harmony":
        return f.full_harmony
    if kind == "want":
        a, b = _TRIAD_OF_WANG[rest]
        return a in f.branches and b in f.branches and rest not in f.branches
    if kind == "hapmany":
        return f.combine_count >= HAP_MANY_MIN
    if kind == "sinsal":
        name, _, many = rest.partition(":")
        if many:
            return dict(f.sinsal_counts).get(canonical_sinsal_name(name), 0) >= SINSAL_MANY_MIN
        return canonical_sinsal_name(name) in f.sinsal
    if kind == "void":
        return rest in f.void
    if kind == "even":
        return f.even_perfect if rest == "perfect" else f.even
    if kind == "pillarflow":
        if rest != "split":
            return True
        mg, dg = _GROUP_OF.get(f.month_god), _GROUP_OF.get(f.day_god)
        return bool(mg and dg and mg != dg)
    if kind == "seat":
        return f.day_branch in _PHASE_BRANCHES[rest]
    if kind == "many":
        return sum(1 for b in f.branches if b in _PHASE_BRANCHES[rest]) >= PHASE_MANY_MIN
    if kind == "season":
        return bool(f.month_branch) and f.month_branch in _SEASON_BRANCHES[rest]
    if kind == "lean":
        return f.lean == rest
    if kind == "sex":
        return f.sex == rest
    if kind == "hiddenroot":
        return f.hidden_root
    return False


def when_holds(when: str, facts: ChartFacts) -> bool:
    """`when`(조건 낱개를 '+' 로 이은 것)이 이 명식에서 성립하는가.

    `luck:<군>` 과 `luckrole:<역할>` 이 함께 있으면 낱개 성립에 더해 '그 군의 오행이 그 역할'이어야
    한다 — "지금 운에 재성이 좋지 않게 들어와"는 재성의 오행이 기신일 때만 참이다(2026-12-03 검수:
    따로 판정해 재성 운과 다른 글자의 기신이 겹친 명식에도 나갔다).
    """
    atoms = when.split("+")
    if not all(_atom_holds(atom, facts) for atom in atoms):
        return False
    groups = [a.partition(":")[2] for a in atoms if a.startswith("luck:")]
    roles = [a.partition(":")[2] for a in atoms if a.startswith("luckrole:")]
    if groups and roles:
        if facts.day_element not in _sv._ELEMENTS:
            return False
        role_of = dict(facts.element_roles)
        return all(
            role_of.get(_sv._group_element(facts.day_element, g)) == r
            for g in groups for r in roles
        )
    return True


_ATOM_LABELS: dict[str, str] = {
    "stemclash": "천간충", "anyclash": "지지충", "punish": "형", "punish:인사신": "寅巳申 형",
    "punish:자묘": "子卯 형",
    "harmony:full": "삼합 완성",
    "hapmany": "합이 여럿", "even": "오행이 고른 명식", "pillarflow": "기둥의 흐름",
    "pillarflow:split": "월지·일지의 결이 다름", "side:weak": "신약 쪽", "side:strong": "신강 쪽",
    "inout:yin_yang": "일간은 음·바깥 기둥은 양", "inout:yang_yin": "일간은 양·바깥 기둥은 음",
    "void:year": "연주 공망", "void:month": "월주 공망", "void:hour": "시주 공망",
    "seat:생지": "일지가 寅申巳亥", "seat:왕지": "일지가 子午卯酉", "seat:고지": "일지가 辰戌丑未",
    "many:생지": "寅申巳亥가 셋 이상", "many:왕지": "子午卯酉가 셋 이상",
    "many:고지": "辰戌丑未가 셋 이상",
    "lean:편": "편 계열 십성이 대부분", "lean:정": "정 계열 십성이 대부분",
    "daymonth:same": "일지·월지 십성군이 같음", "daymonth:gen": "일지·월지 십성군이 서로 생함",
    "daymonth:ctrl": "일지·월지 십성군이 서로 극함", "ganyeo:many": "간여지동 기둥이 둘 이상",
    "luckclash": "지금 대운·세운 지지가 일지를 충",
    "bingjon": "같은 글자가 옆 기둥에 붙은 병존",
    "bingjon:day": "일지가 낀 지지 병존",
    "samjon": "같은 글자가 세 기둥에 연달아 붙은 삼존",
    "samjon:day": "월지·일지·시지가 같은 글자인 삼존",
    "side:verystrong": "태신강", "side:veryweak": "태신약",
    "even:perfect": "오행이 고르고 정 계열에 충·흉살이 없는 명식",
    "hwagae:open": "辰戌丑未가 삼합 짝을 만남(열린 화개)",
    "hwagae:sealed": "辰戌丑未가 삼합 짝을 못 만남(덮인 화개)",
    "lucktwin": "지금 대운·세운에 일간·일지와 같은 글자",
    "lucktwin:deep": "원국 병존 글자가 지금 대운·세운에 또 들어옴",
    "sex:남": "남성 명식", "sex:여": "여성 명식",
    "hiddenroot": "일지 지장간에 일간과 같은 글자와 일간을 생하는 글자가 함께 있음",
}
_STAGE_KO = {
    "성장기": "자라는 때", "왕성기": "한창때", "쇠퇴기": "노련한 때", "재생기": "씨앗인 때",
}
_STATE_KO = {"excess": "많음", "absent": "표면에 없음", "single": "표면에 한 글자"}
_HEAD_KO = {
    "stem": "일간", "branch": "일지·월지", "ilju": "일주", "god": "", "daygod": "일지",
    "monthgod": "월지", "hourgod": "시주", "polarity": "", "yinyang": "", "clash": "",
    "wonjin": "원진", "gwimun": "귀문", "want": "삼합에서 빠진 글자", "sinsal": "",
}


def _has_batchim(word: str) -> bool:
    """마지막 글자에 받침이 있는가(한글이 아니면 False)."""
    last = word[-1:] if word else ""
    return "가" <= last <= "힣" and (ord(last) - 0xAC00) % 28 != 0


def _iga(word: str) -> str:
    """주격 조사 '이'/'가'."""
    return "이" if _has_batchim(word) else "가"


def _ro(word: str) -> str:
    """조사 '으로'/'로' — ㄹ 받침 뒤는 '로'."""
    last = word[-1:] if word else ""
    rieul = "가" <= last <= "힣" and (ord(last) - 0xAC00) % 28 == 8
    return "으로" if _has_batchim(word) and not rieul else "로"


def atom_label(atom: str) -> str:
    """조건 낱개의 사용자·LLM 표기."""
    if atom in _ATOM_LABELS:
        return _ATOM_LABELS[atom]
    kind, _, rest = atom.partition(":")
    if kind in ("group", "element"):
        name, state = rest.split(":")
        return f"{name} {_STATE_KO[state]}"
    if kind == "elgroup":
        element, group = rest.split(":")
        return f"{element} {group}"
    if kind == "polarity":
        return f"{rest}간"
    if kind == "luck":
        return f"지금 대운·세운에 {rest}"
    if kind == "yinyang":
        return f"{rest}의 글자가 많음"
    if kind == "clash":
        return f"{rest[0]}{rest[1]}충"
    if kind == "season":
        return f"{rest}에 태어남"
    if kind == "stemhap":
        return f"{rest[0]}{rest[1]} 천간합"
    if kind == "yeargod":
        return f"연지 {rest}"
    if kind == "ganyeo":
        return f"간여지동({rest})"
    if kind == "stage":
        return f"일주 12운성 {rest}({_STAGE_KO.get(rest, rest)})"
    if kind == "hourband":
        return f"{rest} 시간대에 태어남"
    if kind == "luckel":
        return f"지금 대운·세운에 {rest}"
    if kind == "yongkind":
        return f"{rest}{_ro(rest)} 잡은 용신"
    if kind == "luckrole":
        return f"지금 대운·세운에 {rest} 오행"
    if kind == "bingjon":
        return f"{rest}{rest} 병존"
    if kind == "onlyhour":
        return f"{rest}{_iga(rest)} 시주에만 있음"
    if kind == "daybranch":
        return f"일지 {rest}"
    if kind == "monthbranch":
        return f"월지 {rest}"
    if kind == "lucktwin":
        return f"지금 대운·세운에 일간·일지와 같은 {rest}(병존과 비슷한 경향)"
    if kind == "bothgod":
        pillar, group = rest.split(":")
        return f"{'월주' if pillar == 'month' else '시주'} 천간·지지 모두 {group}"
    if kind == "sinsal" and rest.endswith(":many"):
        return f"{rest.partition(':')[0]} 두 기둥 이상"
    head = _HEAD_KO.get(kind, "")
    return f"{head} {rest}".strip()


def when_label(when: str) -> str:
    """`when` 전체의 표기 — 낱개 표기를 ' + ' 로 잇는다."""
    return " + ".join(atom_label(a) for a in when.split("+"))


@cache
def load_bank() -> tuple[dict, ...]:
    """말맛 사전 항목(프로세스 캐시). 스키마·lint 는 dictionaries.py 가 맡는다."""
    data = json.loads((_INTERP_DIR / "scene_bank.json").read_text("utf-8"))
    return tuple(data["items"])


def _specificity(when: str) -> tuple[int, int]:
    """대상 우선순위 — 조합 조건, 일주, 일간·지지, 그 밖 순. 작을수록 먼저."""
    atoms = when.split("+")
    head = atoms[0].partition(":")[0]
    rank = {"ilju": 1, "stem": 2, "branch": 2, "daygod": 3, "elgroup": 3}.get(head, 4)
    return (0 if len(atoms) > 1 else rank, 0)


def matched_items(
    result: ManseV2Result, topics: set[str] | frozenset[str], *, minor: bool = False,
    today: date | None = None, role_override: dict[str, str] | None = None,
) -> list[dict]:
    """이 명식에서 성립하고 주어진 영역에 걸치는 말맛 사전 항목(사전 순서).

    `today` 를 넘기면 그 날의 대운·세운으로 `luck:` 조건을 판정한다(없으면 `luck:` 줄은 빠진다).
    `role_override` 는 사용자가 확정한 용신의 역할표(`chart_facts` 참고).

    운에서 일간·일지와 같은 글자가 들어오면(`lucktwin:<글자>`) 그 글자의 병존 줄(`bingjon:<글자>`)을
    조건만 `lucktwin:<글자>` 로 바꿔 끝에 덧붙인다 — 원국에 그 병존이 이미 있으면 병존 줄이 원래
    성립하므로 덧붙이지 않는다.
    """
    if not period_v2_config.SCENE_BANK_ENABLED:
        return []
    facts = chart_facts(
        result, luck_groups=current_luck_groups(result, today),
        luck_elements=current_luck_elements(result, today),
        luck_branches=current_luck_branches(result, today),
        luck_glyphs=current_luck_glyphs(result, today),
        role_override=role_override,
    )
    if facts is None:
        return []
    out: list[dict] = []
    borrowed = facts.twin_glyphs - facts.bingjon_chars
    for item in load_bank():
        item_topics = set(item["topics"])
        if not item_topics & topics:
            continue
        if minor and MINOR_BLOCKED_TOPIC in item_topics:
            continue
        if when_holds(item["when"], facts):
            out.append(item)
    for item in load_bank():
        glyph = item["when"].removeprefix("bingjon:")
        if item["when"].startswith("bingjon:") and glyph in borrowed:
            item_topics = set(item["topics"])
            if item_topics & topics and not (minor and MINOR_BLOCKED_TOPIC in item_topics):
                out.append({**item, "when": f"lucktwin:{glyph}"})
    return out


def _pick(items: list[dict], limit: int, seed: int) -> list[dict]:
    """대상(when)별로 돌아가며 고른다 — 같은 대상은 `MAX_PER_SUBJECT` 줄까지, 줄은 seed 로 돈다."""
    by_subject: dict[str, list[dict]] = {}
    for it in items:
        by_subject.setdefault(it["when"], []).append(it)
    subjects = sorted(by_subject, key=_specificity)
    if subjects:
        shift = seed % len(subjects)
        # 가장 구체적인 묶음(조합·일주)은 앞에 두고, 같은 급 안에서만 날짜로 돌린다.
        head = [s for s in subjects if _specificity(s)[0] <= 1]
        tail = [s for s in subjects if _specificity(s)[0] > 1]
        if tail:
            shift %= len(tail)
            tail = tail[shift:] + tail[:shift]
        subjects = head + tail
    picked: list[dict] = []
    for round_no in range(MAX_PER_SUBJECT):
        for s in subjects:
            pool = by_subject[s]
            if round_no >= len(pool):
                continue
            picked.append(pool[(seed + round_no) % len(pool)])
            if len(picked) >= limit:
                return picked
    return picked


def contrast_lines(
    result: ManseV2Result, topics: set[str] | frozenset[str], *, seed: int = 0,
    limit: int = MAX_ASIDE_CONTRASTS, lead: str | None = None,
) -> list[str]:
    """영역에 맞는 '나란히 보기' 상황 — 이 명식이 해당하는 반응이 있는 상황만.

    중심 영역(`lead`)을 첫 태그로 둔 상황을 먼저 고르고, 같은 급 안에서 seed 로 돌린다.
    """
    facts = chart_facts(result)
    if facts is None:
        return []
    hits: list[tuple[int, dict, set[str]]] = []
    for item in _sv._load("contrast_scenes.json")["items"]:
        if not set(item.get("topics") or ()) & topics:
            continue
        mine = {r["when"] for r in item["reactions"] if when_holds(r["when"], facts)}
        if mine:
            hits.append((len(mine), item, mine))
    if not hits:
        return []
    ordered: list[tuple[int, dict, set[str]]] = []
    for tier in (
        [h for h in hits if h[1]["topics"][0] == lead],
        [h for h in hits if h[1]["topics"][0] != lead],
    ):
        if tier:
            shift = seed % len(tier)
            ordered += tier[shift:] + tier[:shift]
    out: list[str] = []
    for _n, item, mine in ordered[:limit]:
        reactions = item["reactions"]
        if len(reactions) > MAX_CONTRAST_REACTIONS:
            others = [r for r in reactions if r["when"] not in mine]
            room = max(MAX_CONTRAST_REACTIONS - len(mine), 1)
            start = seed % len(others) if others else 0
            keep = {r["when"] for r in (others[start:] + others[:start])[:room]} | mine
            reactions = [r for r in reactions if r["when"] in keep]
        parts = [
            f"{'이 명식(' + r['label'] + ')' if r['when'] in mine else r['label']} → {r['text']}"
            for r in reactions
        ]
        out.append(f"- 나란히 보기 — {item['situation']}: " + " / ".join(parts))
    return out


ASIDE_HEADER = "[곁들임 한마디 — 이 질문 영역에 맞춰 고른 이 명식의 말맛 재료]"
ASIDE_USE_RULE = (
    "쓰는 법: ①답의 본론(결론과 근거)을 먼저 쓰고, 그 사이나 끝에 아래 줄에서 한두 개(가벼운 "
    "질문이면 세 개까지)를 골라 지나가는 말처럼 곁들인다 — 따로 단락이나 소제목을 세우지 않는다. "
    "②'직설' 줄은 "
    "돌려 말하지 말고 '~해요'로 곧게 말한다. 성향과 습관에 한한 것이고, 사건·시기·길흉은 종전대로 "
    "가능성 어미로 쓴다. ③'놀림' 줄은 편을 드는 마음으로 놀린다 — 흉보는 말투나 훈계로 바꾸지 "
    "않고, "
    "놀린 뒤에 그 기질의 쓸모를 한마디 붙인다. ④건강·사고·상실·이별 통보처럼 무거운 질문이면 이 "
    "블록을 쓰지 않는다. ⑤'~의 운이 들어오면'으로 시작하는 줄은 위 자료에 그 운이 들어왔다고 적힌 "
    "기간에만 쓴다 — 운이 왔는지를 스스로 판단하지 않는다. 다만 조건에 '지금 대운·세운에 ○○'이 "
    "붙은 줄은 엔진이 기준일의 대운·세운을 확인한 줄이라 '요즘 그 마음이 드는 까닭'으로 그대로 "
    "쓴다. "
    "⑥'나란히 보기'의 다른 쪽 반응으로 남의 "
    "명식을 추정하지 않는다. ⑦이 줄들은 판정·점수의 근거가 아니다 — 문장을 그대로 옮기지 말고 질문 "
    "상황에 맞춰 풀어 쓴다."
)


def scene_aside_block(
    result: ManseV2Result | None, topics: set[str] | frozenset[str], *,
    minor: bool = False, seed: int = 0, lead: str | None = None, today: date | None = None,
    focus: tuple[str, ...] = (), role_override: dict[str, str] | None = None,
    focus_when: tuple[str, ...] = (),
) -> list[str]:
    """질문 영역에 맞춘 '곁들임 한마디' 블록 — 머리말·쓰는 법·줄 목록. 재료가 없으면 빈 목록.

    Args:
        result: 만세력 계산 결과.
        topics: 질문 영역 태그(`TOPICS` 의 부분집합).
        minor: 미성년 세션 여부 — 참이면 `intimacy` 줄을 내지 않는다.
        seed: 같은 명식·같은 영역에서도 줄이 돌도록 하는 값(날짜 서수·섹션 번호 등, 결정론).
        lead: 질문의 중심 영역(예: 재물 질문의 'money') — 이 영역을 겨냥해 쓴 줄을 가장 먼저 고른다.
            생략하면 `DOMAIN_LEAD` 에서 영역 집합에 맞는 값을 찾는다.
        today: 기준일 — 넘기면 그 날의 대운·세운으로 `luck:` 조건 줄을 판정한다.
        focus: 질문이 콕 집어 물은 성향의 낱말(예: 바람기 질문의 '바람기'·'한눈을 팔') —
            본문에 이 낱말이 든 줄을 가장 먼저 고른다(`focus_words_for`, 2026-12-03 8차).
        role_override: 사용자가 확정한 용신의 {오행: 역할} — `luckrole:`·`yongkind:` 판정에 쓴다.
        focus_when: 질문이 콕 집어 부른 조건 낱개(예: '무관녀' 질문의 `group:관성:absent`) —
            조건에 이 낱개가 든 줄을 가장 먼저 고른다(`ten_god_slang.focus_atoms`, 2026-12-10 10차).
    """
    if result is None or not topics:
        return []
    items = matched_items(result, topics, minor=minor, today=today, role_override=role_override)

    center = lead or next((v for v in DOMAIN_LEAD.values() if v in topics), None)
    if center is None and len(topics) == 1:
        center = next(iter(topics))

    def choose(pool: list[dict], limit: int) -> list[dict]:
        # 첫 영역 태그가 질문의 중심 영역인 줄(그 영역을 겨냥해 쓴 줄)을 가장 먼저, 이어서 질문
        # 영역 집합에 드는 줄, 모자라면 걸친 줄로 채운다.
        # 질문이 콕 집어 물은 성향(focus)이 본문에 든 줄은 그보다도 먼저 고른다.
        hit = [
            it for it in pool
            if (focus and any(w in it["text"] for w in focus))
            or (focus_when and set(it["when"].split("+")) & set(focus_when))
        ]
        rest = [it for it in pool if it not in hit]
        tiers = (
            hit,
            [it for it in rest if it["topics"][0] == center],
            [it for it in rest if it["topics"][0] != center and it["topics"][0] in topics],
            [it for it in rest if it["topics"][0] not in topics],
        )
        chosen: list[dict] = []
        for tier in tiers:
            if len(chosen) < limit:
                chosen += _pick(tier, limit - len(chosen), seed)
        return chosen

    teases = choose([it for it in items if it["kind"] == "tease"], MAX_ASIDE_TEASES)
    others = choose([it for it in items if it["kind"] != "tease"], MAX_ASIDE_OTHERS)
    contrasts = contrast_lines(result, topics, seed=seed, lead=center) if items else []
    if not teases and not others and not contrasts:
        return []
    lines = [ASIDE_HEADER, ASIDE_USE_RULE]
    for it in (*others, *teases):
        lines.append(f"- {_KIND_KO[it['kind']]}({when_label(it['when'])}): {it['text']}")
    lines.extend(contrasts)
    return lines


#: 질문·섹션 도메인 → 생활 영역. 건강은 무거운 주제라 블록을 내지 않고, 이사는 맞는 영역이 없다.
DOMAIN_TOPICS: dict[str, frozenset[str]] = {
    "wealth": frozenset({"money", "spend"}),
    "career": frozenset({"work", "study"}),
    "relationship": frozenset({"love", "family", "fight"}),
    "education": frozenset({"study"}),
    "general": frozenset({"self", "talk", "rest", "family", "eat"}),
}


#: 도메인별 중심 영역 — 곁들임 블록이 이 영역을 겨냥해 쓴 줄을 가장 먼저 고른다.
DOMAIN_LEAD: dict[str, str] = {
    "wealth": "money", "career": "work", "relationship": "love", "education": "study",
    "general": "self",
}


#: 몸이 불편하다는 말의 표지 — 이 말이 든 질문에는 먹는 버릇 줄을 싣지 않는다(무거운 주제).
#: 도메인 분류가 환경(로컬 분류 모델 유무)에 따라 달라질 수 있어 문자열로 한 번 더 막는다.
BODY_COMPLAINT_CUES: tuple[str, ...] = (
    "아프", "아파", "아픈", "안 좋", "안좋", "체했", "체한", "소화", "배탈", "설사", "더부룩",
    "속이 ", "위가 ", "장이 ", "병원", "약을", "약 먹", "수술", "증상", "진단", "치료", "통증",
)


#: 바람기를 콕 집어 묻는 말의 표지와, 그때 먼저 고를 줄의 낱말(2026-12-03 8차 — 데굴님 결정:
#: 바람기는 낱말 그대로 '이런 면이 있으니 주의' 꼴로 말한다). '바람'만으로는 '바람이 있다(소망)'와
#: 갈리지 않아 붙은 말로만 잡는다.
INFIDELITY_CUES: tuple[str, ...] = (
    "바람기", "바람 피", "바람피", "바람을 피", "바람날", "바람 날", "바람둥", "외도", "한눈 팔",
    "한눈팔", "한눈을 팔",
)
#: 먼저 고를 줄은 이 명식 쪽 성향(바람기·한눈을 팖)이다 — '상대가 한눈을 팔면 못 넘긴다' 같은
#: 질투 줄은 고르지 않는다('한눈을 팔'만 두면 그 줄이 먼저 골라졌다, 2026-12-03 검수). 표지에서도
#: '한눈'만 두면 '한눈에 반한'에 걸려 '한눈 팔·한눈팔·한눈을 팔'로 좁혔다.
INFIDELITY_FOCUS: tuple[str, ...] = ("바람기", "한눈을 팔 수")


def focus_words_for(question: str | None) -> tuple[str, ...]:
    """질문이 콕 집어 물은 성향이 있으면 곁들임 블록이 먼저 고를 낱말, 없으면 빈 튜플."""
    text = question or ""
    return INFIDELITY_FOCUS if any(cue in text for cue in INFIDELITY_CUES) else ()


def is_body_complaint(question: str | None) -> bool:
    """질문에 몸이 불편하다는 말이 들었는가 — 먹는 버릇 줄을 뺄지 정하는 데만 쓴다."""
    text = question or ""
    return any(cue in text for cue in BODY_COMPLAINT_CUES)


def topics_for_domain(
    domain: str | None, *, with_luck: bool = False, food: bool = False,
    body_complaint: bool = False,
) -> frozenset[str]:
    """도메인 값(`Domain` 의 문자열)에 맞는 영역 집합 — 대상이 아니면 빈 집합.

    Args:
        domain: 'wealth'·'career'·'relationship'·'education'·'general' 등.
        with_luck: 운의 시기를 묻는 질문이면 참 — '~의 운이 들어오면' 줄(luck)을 함께 고른다.
        food: 음식·끼니를 고르는 질문이면 참 — 먹는 버릇 줄(eat)만 고른다(도메인이 무엇이든).
            건강 질문에는 먹는 버릇 줄을 싣지 않는다(무거운 주제).
        body_complaint: 질문에 몸이 불편하다는 말이 들었으면 참(`is_body_complaint`) — 먹는 버릇
            줄을 뺀다. 음식 질문이면 블록 자체가 나가지 않는다.
    """
    if food:
        blocked = body_complaint or str(domain or "") == "health"
        return frozenset() if blocked else frozenset({"eat"})
    base = DOMAIN_TOPICS.get(str(domain or ""), frozenset())
    if body_complaint:
        base = base - {"eat"}
    return base | {"luck"} if base and with_luck else base


# ── 오늘의 운세 ──────────────────────────────────────────────────────────────


def daily_lines_for(prefix: str, key: str, *, ilju: str | None = None) -> list[str]:
    """오늘의 운세에 쓰는 놀림 줄 — `when` 이 `<prefix>:<key>` 하나인 `daily` 표지 줄(사전 순서).

    Args:
        prefix: 조건 머리(`ilju`·`stem`·`branch`·`daybranch`).
        key: 그 글자(일주는 두 글자).
        ilju: 일주 카드에 실을 줄을 고를 때 그 일주(한자 2자). 주면 그 일주를 `dailySkip` 에 적은
            줄을 뺀다(2026-12-14, docs/17 §49 — 공통 줄이 그 일주의 정리된 성향과 어긋나는 경우).
            일간 탭 한마디처럼 일주를 모르는 자리는 주지 않는다.
    """
    if not period_v2_config.SCENE_BANK_ENABLED:
        return []
    when = f"{prefix}:{key}"
    return [
        str(it["text"]) for it in load_bank()
        if it.get("daily") and it["kind"] == "tease" and it["when"] == when
        and (ilju is None or ilju not in it.get("dailySkip", ()))
    ]


__all__ = [
    "ASIDE_HEADER",
    "ASIDE_USE_RULE",
    "BODY_COMPLAINT_CUES",
    "DOMAIN_LEAD",
    "DOMAIN_TOPICS",
    "INFIDELITY_CUES",
    "INFIDELITY_FOCUS",
    "KINDS",
    "TOPICS",
    "WHEN_RE",
    "ChartFacts",
    "chart_facts",
    "chart_sex",
    "contrast_lines",
    "current_luck_branches",
    "current_luck_elements",
    "current_luck_groups",
    "current_luck_glyphs",
    "daily_lines_for",
    "focus_words_for",
    "is_body_complaint",
    "load_bank",
    "matched_items",
    "scene_aside_block",
    "topics_for_domain",
    "when_holds",
    "when_label",
]
