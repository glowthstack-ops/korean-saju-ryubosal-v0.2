"""LLM 호출 토큰 거버넌스 (docs/09 8장 v2.2.1 개정표 — 전체 한도표).

가드 규칙(docs/09):
- 입력 토큰을 호출 **전** 측정해 상한 초과 시 예외 → 호출자는 Context Reduction 재실행.
- 상한을 늘리는 코드 수정은 금지(사용자 승인 필요) — 한도표는 이 모듈의 단일 상수.
  (v2.2.1 상향은 2026-06-12 사용자 승인 완료 — 해석 사전 직렬화 도입, 품질>토큰.)
- thinking(추론 모드)은 **low 이하**로 제한(절대 원칙 9 v2.2.1) — 설정은
  llm_config.json generation_extras에서 관리, Query Parser는 비활성 유지.
- 모든 호출의 입출력 토큰을 로깅해 상품별 원가 대시보드에 집계하고, **캐시 적중
  토큰을 별도 집계**해 실비용을 추적한다(고정 prefix는 provider 캐시로 흡수).

실제 API 클라이언트(llm_client)는 이 가드를 통과해서만 호출한다.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field


class TokenBudgetExceeded(Exception):
    """입력 토큰 상한 초과 — 호출 전 차단. Context Reduction을 재실행할 것."""


@dataclass(frozen=True)
class CallLimit:
    """호출 유형별 한도 (docs/09 8장 표의 한 행)."""

    max_input_tokens: int
    max_output_tokens: int
    max_output_chars: int | None = None  # 보고서 섹션류는 글자수 상한 병행


# docs/09 8장 전체 한도표(v2.2.1) — 항목·수치 변경은 사용자 승인 필요(임의 상향 금지).
# v2.2.1 상향(2026-06-12 승인): 해석 사전 고정 prefix(~5k, 캐시 대상) 포함분.
# 출력 토큰 상한 = thinking 토큰 + 가시 출력 합산(Gemini maxOutputTokens 동작) — thinking
# (LOW도 ~1.2k 소모)이 가시 답변을 잠식해 잘리지 않도록 여유 확보(2026-06-12 사용자 확정).
# 실제 가시 답변 길이는 max_output_chars + 프롬프트 지시(_LENGTH_INSTRUCTION)가 강제한다.
# report_*_section 입력 상한 10,000→15,000 상향(2026-06-27 사용자 승인): 다년 테마풀이에서
# 월별 흐름(예측 창 전체 12개월)을 축소 없이 보존하기 위함. 초과분은 Context Reduction이 흡수.
# chat_single 12,000→20,000 · chat_compare 14,000→20,000 상향(2026-06-30 사용자 승인): MT 결혼 단계·
# 출력 가드 콘텐츠(Marriage Production Readiness v1)가 관계 질문 입력에 더해지는 분을 흡수.
# chat_single/chat_compare 20,000→22,000 상향(2026-07-22 사용자 승인): 사용자 제공 사실 원장
# ([사용자 제공 정보] 블록, 캡 10건)과 특정일 일운·세대주 분리 디렉티브가 대화 입력에 더해지는
# 분을 흡수 — 대화 연속성(사실 상속) 개선 건.
CALL_LIMITS: dict[str, CallLimit] = {
    # 2026-09-21 데굴님 결정: 22,000→28,000. 방향 질문(방위 활용 수동 블록+목적 16종 표+민속 고지)이
    # 후행 지시문·시스템 프롬프트 예약분과 합쳐 22k를 넘어 Tier 0 트림에서 민속 고지가 잘렸다 —
    # 재료를 잘라내는 대신 상한을 올린다(불필요 항목 점검은 별도, docs/09 §8).
    # 2026-10-27 데굴님 결정("토큰 상향이 필요하다면 그렇게 진행하고, 풀이 품질을 최우선으로"):
    # 28,000→38,000. 실측(dry-run, 운영 플래그, 3명식×6질문): 트림 전 합계(본문+예약)
    # 최대 33,096tok —
    # 연애·이직 질문 6건 전부와 '올해 운세' 2건이 28k를 넘어 Tier 0 에서 신살·방위·삼재·다른 영역
    # 신호가 잘려 나가고 있었다. 위험 예약분(2,000)과 여유 10% 를 더해 38,000(출력·thinking 불변).
    # 2026-11-30 데굴님 결정("인풋 토큰 한도는 50,000까지 증량해. 이건 AI채팅상담과 테마사주 모두
    # 적용해줘"): 38,000→50,000. 실측(dry-run, 운영 플래그, 3명식×6질문 17건, 본문+예약): 생활 장면
    # 2차 전에도 9건이 38,000 을 넘어(최대 44,470tok) Tier 0 에서 신살·방위·삼재 보조층이 빠지고
    # '10년 흐름' 2건은 Tier 1(후보·근거 축소)까지 갔다. 2차 뒤 최대 46,199tok(출력·thinking 불변).
    "chat_single": CallLimit(50_000, 5_000, max_output_chars=1_500),
    # 2026-10-15 데굴님 결정: 동반자가 들어간 대화(chat_compare — 비교·함께보기·동반자 단독 질문)는
    # 입력 제한을 두지 않는다. 가드 자체는 절대 원칙 9 로 남기되 상한을 공급자 컨텍스트 한도
    # (llm_config primary.context_limit = 1,000,000)로 맞춰 Tier 트림이 사실상 발동하지 않는다.
    # 폴백 모델(context_limit 미등록)의 실제 창이 더 작으면 폴백 호출에서 거절될 수 있다.
    "chat_compare": CallLimit(1_000_000, 5_500, max_output_chars=2_400),
    "query_parser": CallLimit(2_000, 300),
    # 2026-10-08 데굴님 승인: 풀이 섹션 입력 상한 15,000 → 18,000. 실측 15,156tok(report_focus_
    # section) 초과 실패 — 같은 날 추가된 격국 정합 표기·화기격 경고·용신 작동성 사유(#6c)로 명식
    # 블록이 커졌다.
    # 선례(docs/09 §8)대로 재료를 잘라내지 않고 상한을 올린다(출력 상한·thinking 정책 불변).
    # 2026-10-08 2차 상향 18,000 → 20,000(데굴님 승인): 총운(report_full_section) 1978년생 명식이
    # 18,247tok 로 다시 초과 실패(job 4540fd5b).
    # 2026-10-25 데굴님 승인("필요하다면 토큰 상한을 증량해"): 20,000 → 22,000. F-11·Y-04 에 채팅
    # 패리티 세운 grounding + 월주 상대 관점 환경 블록(측정 1,456~1,884tok, 보수 추정)이 더해졌다.
    # 직전 초과
    # 사례(18,247tok)에 이 블록이 얹히면 20,000 을 넘을 수 있어 선례대로 재료 대신 상한을 올린다
    # (출력 상한·thinking 불변). 측정 3명식 F-11 13.2~13.8k / Y-04 12.8~14.6k(본문만).
    # 2026-10-27 데굴님 결정(품질 최우선 — 필요하면 상향): 22,000→26,000. 실측(3명식×6상품, 본문+
    # 시스템+페르소나 여유): 최대 21,635tok(RPT_FULL F-20b)로 한도의 98% — 반복 구조·연애 운의 결
    # 블록이 더해져 명식에 따라 Context Reduction(월별 흐름 축소)이 걸릴 수 있어 여유를 둔다.
    # 2026-11-19 데굴님 결정("상한을 증가하는 쪽으로 정리해"): 26,000→36,000. 한해 리포트 Y-04 가
    # 26,818tok 로 초과 실패(job c5450c8d). 11-18 에 기간 섹션 전부에 붙은 '원국 구조 × 운에서 온
    # 글자'·계절 구간·재직 기간 줄의 재현 측정을 본문만으로 재어(24.4k) 시스템+페르소나(약 3.3k)를
    # 빠뜨렸다. 재측정(4명식×전 상품, 본문+시스템+페르소나, 운영 플래그): 최대 29,545tok(RPT_YEAR
    # Y-08), 26,000 초과 섹션 = Y-04·Y-08·J-06·W-07·RL-06·F-20b. 실행 시 이어쓰기 문맥 약 260tok +
    # 여유 20% → 36,000(출력 상한·thinking 불변). 회귀 = test_report_section_token_budget_20261119.
    # 2026-11-30 데굴님 결정(채팅과 함께 50,000 — 위 chat_single 주석): 36,000→50,000. 생활 장면
    # 2차로 고정 prefix 가 늘어 RPT_FOCUS 20섹션 본문 최대 22,543→27,004tok(기본 플래그, 시스템·
    # 페르소나 별도) — 초과 실패가 나기 전에 채팅과 같은 값으로 맞춘다(출력·thinking 불변).
    "report_focus_section": CallLimit(50_000, 8_000, max_output_chars=4_500),
    # 2026-10-15 데굴님 결정: 애정·관계운 궁합 모드에서 상대 운 표(연도·월)가 함께 붙는 섹션
    # (RP-06·RP-07·RP-06-Y*)만 입력 상한 두 배(40,000). 출력·글자수는 집중 섹션과 동일.
    # 2026-10-25: 기준 섹션 22,000 상향에 따라 두 배 불변식 유지(40,000 → 44,000).
    # 2026-10-27: 기준 섹션 26,000 상향에 따라 두 배 불변식 유지(44,000 → 52,000).
    # 2026-11-19: 기준 섹션 36,000 상향에 따라 두 배 불변식 유지(52,000 → 72,000).
    # 2026-11-30: 기준 섹션 50,000 상향에 따라 두 배 불변식 유지(72,000 → 100,000).
    "report_focus_section_pair": CallLimit(100_000, 8_000, max_output_chars=4_500),
    "report_full_section": CallLimit(50_000, 8_000, max_output_chars=4_500),
    "consistency_check": CallLimit(8_000, 500),
    # 일주별 오늘의 운세 60건 배치 문장 교정(JSONL, 하루 1회) — 2026-07-23 계획 승인분.
    # 출력 예산: 60건 × 레코드 상한(헤드라인 120자·장소 60자·로또 80자 + JSON 구조) 실측
    # + 20~30% 헤드룸(test_daily_fortune_polish_guard 의 예산 fixture 가 검증).
    "daily_fortune_polish": CallLimit(30_000, 24_000),
}


def estimate_tokens(text: str) -> int:
    """보수적(과대) 토큰 추정 — ASCII 4자/토큰, 비ASCII(한글·한자) 1자/토큰.

    가드 목적이므로 실제보다 적게 세는 것보다 많게 세는 쪽이 안전하다. 정밀 측정이
    필요하면 호출 측이 카운터를 주입한다(LLMCallGuard(token_counter=...)).
    """
    ascii_chars = sum(1 for ch in text if ord(ch) < 128)
    other_chars = len(text) - ascii_chars
    return math.ceil(ascii_chars / 4) + other_chars


@dataclass
class LLMCallLog:
    """호출 1건의 원가 집계 레코드 (docs/09: 상품별 원가 대시보드 원천)."""

    call_type: str
    input_tokens: int
    output_tokens: int = 0
    # 캐시 적중 입력 토큰(v2.2.1) — 고정 prefix가 provider 캐시에 맞은 분량(할인 비용).
    cached_input_tokens: int = 0
    product_code: str | None = None  # RPT_FULL / RPT_FOCUS / CHAT
    section_id: str | None = None


@dataclass
class LLMCostLedger:
    """프로세스 내 호출 로그 수집기 — 운영에서는 영속 저장소로 교체."""

    entries: list[LLMCallLog] = field(default_factory=list)

    def record(self, log: LLMCallLog) -> None:
        """호출 로그 1건 적재."""
        self.entries.append(log)

    def total_tokens(self) -> tuple[int, int]:
        """(입력 합, 출력 합)."""
        return (
            sum(e.input_tokens for e in self.entries),
            sum(e.output_tokens for e in self.entries),
        )


class LLMCallGuard:
    """호출 유형별 토큰 가드 — 모든 LLM 호출은 이 가드를 거친다."""

    def __init__(
        self,
        call_type: str,
        ledger: LLMCostLedger | None = None,
        token_counter=estimate_tokens,
    ) -> None:
        """call_type은 CALL_LIMITS의 키여야 한다.

        Raises:
            KeyError: 한도표에 없는 호출 유형(임의 유형 추가 금지).
        """
        self._limit = CALL_LIMITS[call_type]
        self._call_type = call_type
        self._ledger = ledger
        self._count = token_counter

    @property
    def limit(self) -> CallLimit:
        """이 호출 유형의 한도."""
        return self._limit

    def check_input(self, prompt_text: str, reserve_tokens: int = 0) -> int:
        """입력 토큰 측정 — 상한 초과 시 호출 전 예외(docs/09 가드 규칙).

        Args:
            prompt_text: 측정 대상 본문(직렬화된 payload).
            reserve_tokens: 직렬화 후 별도로 덧붙는 고정 오버헤드(시스템 프롬프트·후행
                지시문 등)를 위해 미리 떼어두는 예약분. 유효 한도 = 상한 − reserve로
                보아, 총 입력(payload+오버헤드)이 상한을 넘으면 차단한다. 한도 상수 자체는
                바꾸지 않는다(절대 원칙 9).

        Returns:
            측정된 payload 토큰 수(로깅용 — 예약분 미포함).
        """
        tokens = self._count(prompt_text)
        if tokens + reserve_tokens > self._limit.max_input_tokens:
            raise TokenBudgetExceeded(
                f"{self._call_type}: 입력 {tokens + reserve_tokens}tok > 상한 "
                f"{self._limit.max_input_tokens}tok — Context Reduction 재실행 필요"
            )
        return tokens

    def request_params(self) -> dict:
        """API 호출 파라미터 — 출력 상한만 강제.

        thinking은 절대 원칙 9(v2.2.1)에 따라 **low 이하**로 제한하되, 수준 설정은
        llm_config.json의 generation_extras에서만 관리한다(Query Parser는 비활성).
        이 dict에 thinking 파라미터를 추가하는 변경은 금지 — 설정 파일 단일 관리.
        """
        return {"max_tokens": self._limit.max_output_tokens}

    def record(
        self, input_tokens: int, output_tokens: int,
        product_code: str | None = None, section_id: str | None = None,
        cached_input_tokens: int = 0,
    ) -> LLMCallLog:
        """호출 결과 토큰을 로깅(원가 집계 — 캐시 적중분 별도)."""
        log = LLMCallLog(
            call_type=self._call_type,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cached_input_tokens=cached_input_tokens,
            product_code=product_code,
            section_id=section_id,
        )
        if self._ledger is not None:
            self._ledger.record(log)
        return log
