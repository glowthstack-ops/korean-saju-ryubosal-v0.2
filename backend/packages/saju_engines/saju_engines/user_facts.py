"""사용자 제공 사실 원장 — 추출·병합·만료 (2026-07-22 P0, GPT 검토안 승인).

배경: 이전 질문 원문을 상속하지 않는 구조에서 사용자가 밝힌 사실("이미 계약 끝냈고",
"잔금만 남았어", "그날이 손없는 날이래")이 매 턴 증발해 답변이 모순·되묻기로 흐르던
결함(2026-07-22 테스터 스레드). 원문 전체를 다시 붙이는 대신, 사용자 명시 사실만
슬롯 단위로 축적해 LLM 입력에 compact 블록으로 주입한다.

쓰기 정책(불변식): 저장 대상은 **사용자 명시 발화**뿐이다 — 엔진 결과·LLM 해석·추론
기록 금지. 추출은 rules-first(정규식)이며 LLM을 쓰지 않는다(절대원칙 1·9).
"""

from __future__ import annotations

import re
from datetime import date

from saju_shared_types.conversation import ConversationState, UserFact
from saju_shared_types.intent import Granularity

from .job_change_report import JOB_CHANGE_REPORT_RE, is_job_change_report
from .job_separation import BARE_SEPARATION_RE, JOB_SEPARATION_PATTERN, is_bare_job_separation
from .time_parser import parse_time

# 슬롯별 추출 패턴 — 매칭된 '문장 절'을 인용(quote)으로 보존한다(정규화 값보다 오해석이
# 적다). singleton=True인 키는 스레드에 1건만 유지하고 재진술 시 supersede(정정 이력).
# 2026-07-22 커버리지 확대: 테스터 실문장 4종("이사가 결정되었어"·"계약서는 이미 다 썼고"·
# "8월 신청·9월 공사"·"주택을 사기 위한 대출")이 전부 미추출(원장 빈 채 유지 → '다시
# 백지에서 시작' 재현)이던 결함 — 실대화 동사·계획 진술·용도 진술 슬롯 보강.
_FACT_RULES: list[tuple[str, re.Pattern[str], bool]] = [
    # 완료 진술 — "이미 계약도 끝냈고", "계약서는 이미 다 썼고", "보증금은 냈어" (누적)
    (
        "completed",
        re.compile(
            r"(?:이미|벌써|다)\s*[^.!?\n]{0,24}?(?:했|썼|냈|됐|받았|맺었|끝났|끝냈|완료|마쳤)"
            r"|[^.!?\n]{1,30}?(?:끝냈|완료했|마무리했|마쳤)"
        ),
        False,
    ),
    # 잔여 절차 — "잔금만 남았", "대출, 인테리어 등이 남아있는데" (누적)
    ("remaining", re.compile(r"[^.!?\n]{1,45}?(?:만\s*남|남아\s*있|남았)"), False),
    # 확정 일정 — "9월 30일에 이사가 예정/결정되었어", "10월로 확정" (단수 — 재진술 시 정정)
    (
        "fixed_schedule",
        re.compile(
            r"(?:\d{4}년\s*)?\d{1,2}월(?:\s*\d{1,2}일)?[^.!?\n]{0,16}?"
            r"(?:예정|확정|결정|하기로|정해[졌져]|가기로|잡[혔았]|계약[했함])"
        ),
        True,
    ),
    # 일정 계획 진술 — "8월에는 대출 신청·업체 선정", "공사는 9월에 진행" (누적)
    (
        "planned_task",
        re.compile(
            r"\d{1,2}월[^.!?\n]{0,20}?(?:신청|선정|진행|공사|입주|잔금|계약|이사|시작|마무리)"
            r"|(?:공사|잔금|입주|계약|대출|인테리어)[^.!?\n]{0,12}?\d{1,2}월"
        ),
        False,
    ),
    # 당일 계획 — "그 날은 짐만 옮기는 날이야" (단수)
    (
        "day_plan",
        re.compile(r"그\s*날은[^.!?\n]{1,30}?(?:날이야|날이에요|날임)|짐만\s*옮기"),
        True,
    ),
    # 명시 용도 — "주택을 사기 위한 대출" (단수)
    ("stated_purpose", re.compile(r"[^.!?\n]{1,24}?위한\s*(?:대출|자금|계약|돈|투자)"), True),
    # 변경 불가 진술 — "어쩔 수 없어", "날짜 못 바꿔" (단수)
    ("unchangeable", re.compile(r"어쩔\s*수\s*없|못\s*바꾸|바꿀\s*수\s*없|무를\s*수\s*없"), True),
    # 속설 조건 — "손없는 날이래" (단수)
    ("folk_condition", re.compile(r"손\s*없는\s*날"), True),
    # 관계 현재형 사실(P0-B3, RELATIONSHIP_EVENT_SYSTEM 부록 C-3) — evidence ledger 전용.
    # 해소·상태 저장은 relationship_state_resolver/ConversationState.relationship_states가
    # 담당(소유권 분리). **누적 슬롯**(2026-07-24 폐쇄 보완): 전역 singleton이면 다중 상대
    # (현재 연인+전 연인+별거 배우자)의 원문 evidence가 마지막 발화에 supersede돼 유실된다 —
    # 정정 판정은 resolver가 하고 ledger는 양쪽 원문을 보존한다.
    # scope=global(extract에서 지정) — 주제 전환이 배우자 사실을 지우면 안 된다.
    (
        "relationship_status",
        re.compile(
            r"(?:남자\s*친구|여자\s*친구|남친|여친|애인|연인)[^.!?\n]{0,10}?(?:있|생겼|헤어졌)"
            r"|사귀고\s*있|연애\s*중|썸|약혼|결혼\s*준비\s*중|별거\s*중"
            r"|(?:남편|아내|와이프|배우자)[^.!?\n]{0,12}?(?:별거|이혼|있)"
        ),
        False,
    ),
    # 직장 이탈 진술(2026-10-13 데굴님 지시) — 해고·퇴사 통보·권고사직은 한 계열. 사용자가 직접 알린
    # 사건이라 이후 턴에서 재직 전제(현 직장에서 인정 등)로 답하지 않게 남긴다. (단수 supersede)
    (
        "job_separation",
        # 어휘는 job_separation 모듈의 원문을 그대로 쓴다(2026-12-11: 따로 적어 둔 탓에 '실업'·
        # '쫓겨났'이 이쪽에만 빠져 있었다).
        re.compile(rf"[^.!?\n]{{0,16}}?(?:{JOB_SEPARATION_PATTERN})[^.!?\n]{{0,12}}"),
        True,
    ),
    # 이직 완료 진술(2026-10-28 데굴님 승인) — "이직을 했는데", "회사 옮겼어", "아니 난 이직을
    # 했다니까".
    # 사용자가 직접 알린 **이미 일어난** 이직. 이후 턴에서 앞으로의 이직·채용 제안·면접 시기를 다시
    # 전망하지 않게 남긴다(실로그: 두 스레드에서 '이직을 했다'를 알린 뒤에도 2027년 이직 창을 서술).
    # 판정 SSOT 는 job_change_report(가정·부정·제3자 제외). (단수 supersede)
    ("job_changed", JOB_CHANGE_REPORT_RE, True),
    # 혼인 상태 정정 — "기혼이라고 했는데 이혼했어" (단수 supersede)
    ("marital_correction", re.compile(r"이혼했|사별했|재혼했"), True),
    # 배제 조건(2026-10-01 실로그 커튼 색: "붉은색은 좀 그래. 다른색을 추천해줘" 뒤 두 턴 만에 다시
    # 붉은색을 대안으로 제시) — 사용자가 거른 선택지·선호 밖 조건. 도메인 무관(색·방향·시기·직종).
    # docs/03 Q7 excludeOptions 의 대화 계층 일반화. (누적)
    (
        "excluded_option",
        re.compile(
            r"[가-힣A-Za-z0-9·]{1,14}?(?:은|는|이|가)?\s*(?:좀\s*그래|별로|싫|부담스|부담이|내키지"
            r"|말고\s|빼고\s|제외|안\s*돼|안\s*될\s*것|못\s*하겠|곤란|피하고\s*싶)"
        ),
        False,
    ),
    # 사용자 명리 주장(2026-10-01) — "인성과다라서", "내 용신이 금인데" 처럼 사용자가 스스로 내린
    # 명리 해석. 엔진 사실이 아니라 **확인이 필요한 전제**로 저장·표기한다(출처 혼동 차단). (누적)
    (
        "user_claim",
        re.compile(
            r"(?:인성|식상|재성|관성|비겁|비견|겁재|식신|상관|정재|편재|정관|편관|정인|편인)"
            r"\s*(?:이|가)?\s*(?:과다|과잉|태과|부족|많|없|약)"
            r"|(?:용신|기신|희신|구신)\s*(?:이|은)?\s*[가-힣]{1,3}\s*(?:이라|라서|인데|이잖|라고)"
            r"|신강|신약|(?:목|화|토|금|수)\s*(?:기운이|이)\s*(?:많|강|약|부족|과다)"
        ),
        False,
    ),
]

# 관계 슬롯의 제3자 발화 배제 — 친구·가족의 연애 사실을 사용자 원장에 넣지 않는다(C-3).
_REL_FACT_KEYS = frozenset({"relationship_status", "marital_correction"})
# state-only 사실(P0-B3 폐쇄 보완, 2026-07-24) — 관계 사실은 상태 해소 전용이며
# 기존 범용 fact 블록으로 LLM에 노출하지 않는다. 무구조 문장 노출은 대상·시간성·정정
# 상태를 잃는다 — 통합 관계 컨텍스트+안전 가드가 준비된 뒤(P0-B4/P5)에만 별도 경로로.
_STATE_ONLY_FACT_KEYS = frozenset({"relationship_status", "marital_correction"})
_REL_THIRD_PARTY_RE = re.compile(
    r"(?:친구|동생|언니|누나|형|오빠|엄마|아빠|어머니|아버지|부모님|동료|지인|딸|아들)"
    r"(?:의|네)?\s*(?:남자\s*친구|여자\s*친구|남친|여친|애인|연인|남편|아내|와이프|배우자)"
)
# 가정형 발화 배제 — "헤어지면 어떻게 될까"를 사실로 저장하지 않는다.
_REL_HYPOTHETICAL_RE = re.compile(r"(?:[하지]면\s*(?:어떻|어떨|어찌)|다면)")

# 직장 이탈 슬롯 가드(2026-10-14 검수) — 어휘만으로 기록하면 "해고 당할까"(걱정)·"남편이 해고됐어"
# (제3자)·"직원을 해고하려는데"(고용주)까지 본인 실직 사실로 남아 이후 턴 내내 '재직 전제 금지'가
# 주입된다(절대원칙 7). 본인이 겪은 완료형 보고만 기록한다.
_JOB_FACT_KEY = "job_separation"
_JOB_DONE_RE = re.compile(
    r"받았|당했|됐|되었|했어|했고|했는데|했습니다|들었|잘렸|짤렸|잘림|짤림|[쫓쫒]겨났|나가라고"
    r"|잃었"
)
_JOB_HYPOTHETICAL_RE = re.compile(
    r"당할까|될까|당하면|되면|하려는데|하려고|려면|안\s*당하|소문|가능성|걱정|두려|으면"
)
_JOB_THIRD_PARTY_RE = re.compile(
    r"(?:남편|아내|와이프|신랑|친구|동생|언니|누나|형|오빠|엄마|아빠|어머니|아버지|부모님|동료"
    r"|지인|딸|아들|직원|부하|팀원|후배|선배)(?:이|가|은|는|도|을|를)?\s*[^.!?\n]{0,10}?"
    r"(?:해고|권고|정리|구조|실직|실업|퇴사|잘렸|짤렸|[쫓쫒]겨|잃)"
)

_SENT_SPLIT_RE = re.compile(r"[.!?\n]+")
_MAX_QUOTE = 80
_MAX_FACTS = 12  # 주입 캡과 별개의 저장 캡 — 오래된 누적 사실부터 밀어낸다.
_REL_FACT_SUBCAP = 4  # 관계 evidence 전용 sub-cap(P1-0) — 비관계 사실 잠식 방지.


def _clause_of(text: str, span_start: int) -> str:
    """매칭 위치가 속한 문장 절(quote) — 앞뒤 문장 경계로 자르고 길이 캡."""
    start = 0
    for m in _SENT_SPLIT_RE.finditer(text):
        if m.start() >= span_start:
            return text[start:m.start()].strip()[:_MAX_QUOTE]
        start = m.end()
    return text[start:].strip()[:_MAX_QUOTE]


#: 일정 슬롯 — 인용 속 날짜·달의 연도를 발화일 기준으로 보충해 둔다(`UserFact.stated_date`).
#: 직장 이탈(2026-12-11)도 일이 일어난 때를 남긴다 — "지난달에 쫓겨났는데?"의 '지난달'은 뒤 턴이
#: 되면 어느 달인지 알 수 없다.
_DATED_FACT_KEYS = frozenset({"fixed_schedule", "planned_task", "job_separation"})
_DATE_IN_QUOTE_RE = re.compile(r"\d{1,2}\s*월")
#: 사건이 일어난 때를 가리키는 상대 시점어 — 직장 이탈 인용에서만 달력으로 바꾼다.
_RELATIVE_EVENT_TIME_RE = re.compile(
    r"오늘|어제|그저께|그제|지난\s*주|이번\s*주|지난\s*달|저번\s*달|이번\s*달|이달"
)


def _stated_date(quote: str, today: date, *, relative: bool = False) -> str | None:
    """인용 속 날짜·달의 달력 환산('YYYY-MM-DD' | 'YYYY-MM') — 시점 파서 규칙 그대로.

    근사 날짜('2월 12일 정도')는 말한 날짜(앵커)를 돌려준다. 달·날 단위가 아니면 None.
    relative=True 면 '지난달·어제' 같은 상대 시점어도 받는다(사건이 일어난 때).
    """
    if not _DATE_IN_QUOTE_RE.search(quote) and not (
        relative and _RELATIVE_EVENT_TIME_RE.search(quote)
    ):
        return None
    tr, _scope = parse_time(quote, today)
    kinds = ("absolute", "relative") if relative else ("absolute",)
    if tr is None or tr.type not in kinds or not tr.start:
        return None
    if tr.anchor_dates:
        return tr.anchor_dates[0].date
    if tr.granularity in (Granularity.DAY, Granularity.MONTH) and tr.start == (tr.end or tr.start):
        if relative:
            return _not_future(tr.start, quote, today)
        return tr.start
    return None


def _not_future(value: str, quote: str, today: date) -> str | None:
    """이미 일어난 일의 날짜가 오늘 뒤로 환산됐으면 한 해 앞으로 당긴다.

    시점 파서는 연도 없는 달을 다가오는 쪽으로 잡는다(계획 날짜용). 겪은 일('3월에 해고됐어')에는
    맞지 않으므로, 연도를 직접 말하지 않았을 때만 한 해 앞 같은 달·날로 바꾼다. 연도를 말했는데
    미래면 환산하지 않는다(None).
    """
    now = today.isoformat()[: len(value)]
    if value <= now:
        return value
    if re.search(r"\d{4}\s*년|내년|후년", quote):
        return None
    return f"{int(value[:4]) - 1}{value[4:]}"


def _stated_date_ko(value: str) -> str:
    """'2027-02-12' → '2027년 2월 12일', '2027-02' → '2027년 2월'."""
    parts = value.split("-")
    out = f"{int(parts[0])}년 {int(parts[1])}월"
    return out + (f" {int(parts[2])}일" if len(parts) >= 3 else "")


def _job_fact_ok(quote: str) -> bool:
    """직장 이탈 인용이 본인의 완료형 보고인가(가정·제3자·고용주 발화 제외)."""
    return bool(
        _JOB_DONE_RE.search(quote)
        and not _JOB_HYPOTHETICAL_RE.search(quote)
        and not _JOB_THIRD_PARTY_RE.search(quote)
    )


def extract_user_facts(
    text: str, turn: int, today: date | None = None, *, job_context: bool = False,
) -> list[UserFact]:
    """이번 턴 발화에서 사용자 명시 사실을 추출한다(rules-first, LLM 미사용).

    Args:
        text: 사용자 발화 원문.
        turn: 이번 턴 번호(source_turn 기록).
        today: 발화한 날. 주면 일정 슬롯의 연도 없는 날짜·달을 달력으로 환산해 둔다.
        job_context: 대화가 직업 이야기 중이거나 실직 사실이 이미 저장돼 있는가. True 면 일터
            낱말 없이 '잘렸다·쫓겨났다'만 말한 절도 직장 이탈 사실로 받는다(2026-12-11).

    Returns:
        추출된 UserFact 목록 — 같은 절에서 같은 key가 중복 매칭되면 1건만.
    """
    out: list[UserFact] = []
    seen: set[tuple[str, str]] = set()
    for key, pat, _singleton in _FACT_RULES:
        for m in pat.finditer(text):
            quote = _clause_of(text, m.start())
            if not quote or (key, quote) in seen:
                continue
            # 관계 슬롯 가드(C-3) — 제3자·가정형 발화는 사용자 사실 원장에 넣지 않는다.
            if key in _REL_FACT_KEYS and (
                _REL_THIRD_PARTY_RE.search(quote) or _REL_HYPOTHETICAL_RE.search(quote)
            ):
                continue
            # 직장 이탈 슬롯 가드 — 본인의 완료형 보고만(가정·제3자·고용주 발화 제외).
            if key == _JOB_FACT_KEY and not _job_fact_ok(quote):
                continue
            # 이직 완료 슬롯 가드 — 가정·소원·부정·제3자 절 제외(job_change_report SSOT).
            if key == "job_changed" and not is_job_change_report(quote):
                continue
            seen.add((key, quote))
            # 관계 사실은 scope=global — 주제 전환(topic reset)이 배우자·연애 사실을
            # 지우면 안 된다(C-3 §10). 그 외 슬롯은 기존 topic scope 유지.
            scope = "global" if key in _REL_FACT_KEYS else "topic"
            stated = (
                _stated_date(quote, today, relative=key == _JOB_FACT_KEY)
                if today is not None and key in _DATED_FACT_KEYS else None
            )
            out.append(UserFact(
                key=key, quote=quote, source_turn=turn, scope=scope, stated_date=stated,
            ))
    # 일터 낱말 없는 '잘렸다·쫓겨났다' — 직업 맥락일 때만 직장 이탈 사실로 받는다.
    if job_context and is_bare_job_separation(text):
        bare = BARE_SEPARATION_RE.search(text)
        quote = _clause_of(text, bare.start()) if bare else ""
        if quote and (_JOB_FACT_KEY, quote) not in seen and _job_fact_ok(quote):
            out.append(UserFact(
                key=_JOB_FACT_KEY, quote=quote, source_turn=turn, scope="topic",
                stated_date=(
                    _stated_date(quote, today, relative=True) if today is not None else None
                ),
            ))
    # 같은 절이 fixed_schedule과 planned_task에 겹치면 구체적인 쪽(fixed)만 남긴다.
    fixed_quotes = {f.quote for f in out if f.key == "fixed_schedule"}
    return [f for f in out if not (f.key == "planned_task" and f.quote in fixed_quotes)]


def merge_user_facts(
    state: ConversationState,
    new_facts: list[UserFact],
    topic_reset: bool,
) -> list[UserFact]:
    """상태의 사실 원장에 이번 턴 추출분을 병합한다.

    규칙: ①주제 전환(topic_reset)이면 scope='topic' 기존 사실 만료 ②단수 키(확정
    일정 등)는 새 진술이 오면 기존 건을 corrected로 대체하고 이전 인용을 이력으로 보존
    ③누적 키는 동일 인용 중복만 제거 ④저장 캡 초과 시 오래된 것부터 제거(정정 이력
    우선 보존).
    """
    singleton_keys = {k for k, _p, s in _FACT_RULES if s}
    kept = [
        f for f in state.user_facts
        if not (topic_reset and f.scope == "topic")
    ]
    for nf in new_facts:
        if nf.key in singleton_keys:
            prev = next(
                (f for f in kept if f.key == nf.key and f.status == "confirmed"), None
            )
            if prev is not None:
                if prev.quote == nf.quote:
                    continue  # 동일 재진술 — 갱신 불요
                kept = [f for f in kept if f is not prev]
                nf = nf.model_copy(
                    update={"status": "confirmed", "superseded_quote": prev.quote}
                )
                # 직장 이탈을 다시 말한 것은 같은 일의 보충이다 — 앞서 남긴 사건 시점을 잃지 않는다.
                if nf.key == _JOB_FACT_KEY and nf.stated_date is None and prev.stated_date:
                    nf = nf.model_copy(update={"stated_date": prev.stated_date})
        elif any(f.key == nf.key and f.quote == nf.quote for f in kept):
            continue
        kept.append(nf)
    # 관계 evidence sub-cap(P1-0 retention, RELATIONSHIP_EVENT_SYSTEM) — 누적형 관계
    # 사실이 전체 원장(cap 12)을 잠식해 이사·계약 등 비관계 사실을 밀어내지 않게
    # 관계 슬롯만 최근 N건으로 제한한다. 오래된 관계 원문이 잘려도 현재 상태의 SSOT는
    # relationship_states이므로 상태 손실은 없다(ledger 최소 evidence만 유지).
    rel_active = [f for f in kept if f.key == "relationship_status"]
    if len(rel_active) > _REL_FACT_SUBCAP:
        drop = set(map(id, rel_active[: len(rel_active) - _REL_FACT_SUBCAP]))
        kept = [f for f in kept if id(f) not in drop]
    if len(kept) > _MAX_FACTS:
        kept = kept[-_MAX_FACTS:]
    return kept


_KEY_KO = {
    "completed": "완료됨",
    "remaining": "남은 절차",
    "fixed_schedule": "확정 일정",
    "planned_task": "일정 계획",
    "day_plan": "당일 계획",
    "stated_purpose": "명시 용도",
    "unchangeable": "변경 불가",
    "folk_condition": "속설 조건",
    "excluded_option": "배제 조건",
    "user_claim": "사용자 명리 해석",
    "job_separation": "직장 이탈(사용자 진술)",
    "job_changed": "이직 완료(사용자 진술)",
}
# 라벨 뒤에 붙는 취급 주석 — 배제 조건은 대안 재제시 금지, 사용자 해석은 엔진 판정과 대조.
_KEY_NOTE = {
    "job_separation": (
        "사용자가 직접 알린 사건(해고·퇴사 통보·권고사직 계열) — 재직 중이라는 전제로 답하지 말 것"
    ),
    "job_changed": (
        "사용자가 직접 알린 사건 — 이직은 이미 일어났다. 앞으로의 이직·채용 제안·면접·"
        "스카우트 시기를 서술하지 말고, 현 직장 적응·업무 부담·안정 시기의 흐름으로 답할 것"
    ),
    "excluded_option": "사용자가 거른 선택지 — 대안으로 다시 제시하지 말 것",
    "user_claim": (
        "사용자 자신의 해석 — 엔진 판정([원국·명식 구조]·용희기구한)과 대조해 "
        "다르면 그 차이를 밝힐 것"
    ),
}


def user_facts_block(facts: list[UserFact], cap: int = 10) -> str | None:
    """LLM 입력용 [사용자 제공 정보] 블록 — 최근 cap건, 없으면 None.

    사실과 모순되는 서술·이미 밝힌 내용 되묻기를 차단하는 근거 블록이다. 인용 원문을
    그대로 노출하며, 정정된 단수 슬롯은 이전 진술을 함께 표기해 혼동을 막는다.
    """
    # state-only 사실 제외(P0-B3) — 관계 사실은 relationship_states 해소 전용,
    # 범용 블록 노출 금지(출력 불변 보장). 통합 관계 컨텍스트(P0-B4/P5)에서만 소비.
    facts = [f for f in facts if f.key not in _STATE_ONLY_FACT_KEYS]
    if not facts:
        return None
    lines = [
        "[사용자 제공 정보 — 대화에서 사용자가 직접 밝힌 사실. 아래 내용과 모순되게 "
        "서술하지 말고, 이미 밝힌 사실을 다시 묻지 말 것. 이 사실들은 사용자가 알려준 "
        "정보이지 사주에서 읽어낸 것이 아니다 — '…로 보여요/읽혀요'처럼 점친 듯 되풀이하지 "
        "말고, 사실은 사실로 받아 그 위에서 풀이할 것]"
    ]
    for f in facts[-cap:]:
        label = _KEY_KO.get(f.key, f.key)
        line = f"- ({label}) “{f.quote}”"
        if f.stated_date:
            # 연도 없는 날짜는 발화일 기준 달력 환산을 병기 — 해를 추측하지 않게 한다.
            line += f" [달력 환산: {_stated_date_ko(f.stated_date)}]"
        if f.key in _KEY_NOTE:
            line += f" ← {_KEY_NOTE[f.key]}"
        if f.superseded_quote and f.key == _JOB_FACT_KEY:
            # 직장 이탈을 거듭 말한 것은 정정이 아니라 같은 일의 보충(시점 등)이다.
            line += f" (같은 일을 앞서 이렇게 말함: “{f.superseded_quote}”)"
        elif f.superseded_quote:
            line += f" (이전 진술 “{f.superseded_quote}”에서 정정됨)"
        lines.append(line)
    return "\n".join(lines)
