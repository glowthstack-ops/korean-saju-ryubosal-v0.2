"""일주별 오늘의 운세 — 서비스 계층 (lazy 생성·락·TTL·단건 조회).

엔진(saju_engines.daily_ilju_fortune)은 순수 계산만, 본 모듈이 캐시·락 등
사이드이펙트를 담당한다. 휘발성 원칙: 오늘(및 익일 선생성) 보드만 TTL 캐시,
과거 본문 저장·조회 없음(공개 API 는 today 전용 — 내부 target_date 는
선생성·테스트 용도로만 받는다).
"""

from __future__ import annotations

import logging
import time
from datetime import date, datetime, timedelta
from functools import lru_cache
from typing import Any
from zoneinfo import ZoneInfo

from saju_engines.daily_flow_brief import build_current_panels, load_flow_brief
from saju_engines.daily_fortune_cache import DailyFortuneCache
from saju_engines.daily_fortune_v2 import (
    DAILY_FORTUNE_MODEL_V2_ENABLED,
    active_content_version,
    compute_board_v2,
)
from saju_engines.daily_ilju_fortune import (
    build_day_context,
    compute_board,
    load_daily_dicts,
    load_daily_dicts_for,
)
from saju_engines.daily_ilju_scene import build_ilju_scenes, stem_quips
from saju_engines.daily_text_policy import sanitize_board
from saju_engines.wealth_growth import daily_wealth_tip
from saju_shared_types.constants import BRANCH_KO, STEM_KO
from saju_shared_types.daily_fortune import (
    DailyFortuneBoard,
    DailyFortuneSingle,
    DailyIljuScene,
    DailyStemTip,
)
from saju_shared_types.enums import Stem

from .daily_beta_registry import (
    BetaDailyPoolRegistry,
    BetaPoolConfig,
    build_registry,
)
from .daily_beta_registry import render as render_beta
from .daily_fortune_export import write_threads_export

_KST = ZoneInfo("Asia/Seoul")
_logger = logging.getLogger(__name__)

#: 시작 preflight 로 구성되는 불변 registry. 요청마다 파일을 다시 읽지 않는다.
_BETA_REGISTRY: BetaDailyPoolRegistry | None = None


def beta_enabled() -> bool:
    """이 배포가 베타 풀 배포인가 — 계정·헤더가 아니라 **배포 단위**로 정한다."""
    return BetaPoolConfig.from_env().enabled


def beta_preflight() -> BetaDailyPoolRegistry | None:
    """앱 시작 시 1회. 실패하면 예외를 그대로 올려 ready 진입을 막는다.

    검증 실패에 legacy 로 조용히 내려가지 않는다 — 테스터 일부가 legacy 를 보고도
    C10 을 본 것으로 피드백하게 된다.
    """
    global _BETA_REGISTRY
    if not beta_enabled():
        _BETA_REGISTRY = None
        return None
    _BETA_REGISTRY = build_registry()
    return _BETA_REGISTRY


def beta_registry() -> BetaDailyPoolRegistry | None:
    return _BETA_REGISTRY
_GENERATE_LOCK_TTL = 60  # 초 — 엔진 생성은 1초 미만이라 넉넉한 안전 상한
_LOCK_WAIT_RETRIES = 20
_LOCK_WAIT_INTERVAL = 0.25

# 일주 표기 정규화 테이블 — 한자("甲子")·한글("갑자") 모두 수용
_ILJU_ALIASES: dict[str, str] = {}
for _stem, _stem_ko in STEM_KO.items():
    for _branch, _branch_ko in BRANCH_KO.items():
        _hanja = f"{_stem.value}{_branch.value}"
        _ILJU_ALIASES[_hanja] = _hanja
        _ILJU_ALIASES[f"{_stem_ko}{_branch_ko}"] = _hanja


def kst_today() -> date:
    """KST 기준 오늘 날짜 (calendar_service 와 동일 기준)."""
    return datetime.now(_KST).date()


def board_ttl_seconds(d: date) -> int:
    """보드 TTL — 운세 날짜 익일 03:00 KST 까지(자정 경계·시계 오차 안전)."""
    expire_at = datetime(d.year, d.month, d.day, 3, 0, tzinfo=_KST) + timedelta(days=1)
    return max(60, int((expire_at - datetime.now(_KST)).total_seconds()))


def seconds_until_next_midnight(now: datetime | None = None) -> int:
    """HTTP Cache-Control max-age 용 — KST 다음 자정까지 남은 초."""
    now = now or datetime.now(_KST)
    tomorrow = (now + timedelta(days=1)).date()
    midnight = datetime(tomorrow.year, tomorrow.month, tomorrow.day, tzinfo=_KST)
    return max(1, int((midnight - now).total_seconds()))


def normalize_ilju(raw: str) -> str | None:
    """일주 표기(한자·한글)를 한자 2자로 정규화 — 무효면 None."""
    return _ILJU_ALIASES.get(raw.strip())


def _generate(d: date) -> DailyFortuneBoard:
    """엔진으로 하루치 보드를 생성한다(결정론 — 경합 중복 생성도 동일 결과).

    사전은 **날짜가 고른다**(OA-6a2) — 과거 날짜는 과거 계약으로 재생돼야 한다.
    v2 플래그(§22, 기본 OFF)가 켜지면 3층 판정 모델로 채점하되 문구 사전은 동일하다.
    """
    ctx, dicts = build_day_context(d), load_daily_dicts_for(d)
    if DAILY_FORTUNE_MODEL_V2_ENABLED:
        return compute_board_v2(ctx, dicts)
    return compute_board(ctx, dicts)


def _active_content_version(d: date) -> str:
    """캐시 namespace — v2 플래그 상태에 따라 갈라진다(§22-6 캐시 오염 방지)."""
    return active_content_version(d)


def get_board(
    cache: DailyFortuneCache | None, today: date | None = None
) -> DailyFortuneBoard:
    """오늘자 보드 반환 — 캐시·생성 경로 뒤에 노출 문장 정책(이모지·기호 제거)을 건다.

    정리는 복사본에만 적용된다(캐시·엔진 출력 바이트 불변). 과거 계약(dict.v1.12 이하)
    보드에 남은 ♪·♥ 도 여기서 걷힌다(2026-09-10 데굴님 지시).

    올해의 흐름·이번 달 흐름 패널은 응답 직전에 **현재 사전**으로 다시 만들어 덮는다(docs/17 §39,
    2026-11-28) — 패널은 세운·월운이 바뀔 때까지 고정이라 하루치 카드의 날짜 계약에 묶을 이유가
    없고, 이렇게 해야 패널 개편이 보드 재생성·LLM 교정 없이 배포 즉시 보인다. 카드(60일주)는
    캐시된 그대로다.

    일주 장면 한마디(docs/17 §41, 2026-12-01)도 같은 방식으로 덧붙인다 — 카드 아래 '이 일주는 이런
    사람' 줄은 오늘의 흐름이 아니라 일주의 평소 모습이라 카드 계약 밖에 둔다.
    일간별 고정 팁('재물을 키우는 습관', §42)도 같다.
    """
    board = _with_current_panels(_get_board_raw(cache, today))
    return sanitize_board(_with_stem_tips(_with_ilju_scenes(board)))


@lru_cache(maxsize=4)
def _current_panel_fields(d: date) -> dict[str, Any]:
    """그 날짜의 두 패널(+요약 칸)을 현재 사전으로 만든다 — 날짜별 프로세스 캐시(결정론)."""
    return build_current_panels(
        build_day_context(d), load_daily_dicts().templates, load_flow_brief(),
    )


#: 덮어쓸 패널 필드 — 보드에 그 패널이 있을 때만(패널이 없던 과거 계약 보드는 그대로 둔다).
_MONTH_PANEL_FIELDS: tuple[str, ...] = ("month_flow", "month_label", "next_month_label")
_YEAR_PANEL_FIELDS: tuple[str, ...] = ("year_flow", "year_label", "year_direction_note")


def _with_current_panels(board: DailyFortuneBoard) -> DailyFortuneBoard:
    """보드의 패널 필드를 현재 사전 기준으로 바꾼 복사본 — 실패하면 원본 그대로(응답 우선).

    캐시된 패널 객체를 그대로 물리면 뒤 단계의 수정이 프로세스 캐시를 오염시킬 수 있어 깊은
    복사본을 싣는다.
    """
    names = (
        (_MONTH_PANEL_FIELDS if board.month_flow is not None else ())
        + (_YEAR_PANEL_FIELDS if board.year_flow is not None else ())
    )
    if not names:
        return board
    try:
        fields = _current_panel_fields(board.fortune_date)
    except Exception:  # noqa: BLE001 — 패널 조립 실패가 오늘의 운세 전체를 막으면 안 된다
        _logger.exception("daily panel overlay 실패 — 캐시된 패널 그대로 응답")
        return board
    update: dict[str, Any] = {}
    for name in names:
        if name not in fields:
            continue
        value = fields[name]
        update[name] = (
            [row.model_copy(deep=True) for row in value] if isinstance(value, list) else value
        )
    return board.model_copy(update=update) if update else board


@lru_cache(maxsize=1)
def _current_ilju_scenes() -> tuple[DailyIljuScene, ...]:
    """60일주 성향 카드를 현재 사전으로 만든다 — 프로세스 캐시.

    날짜를 받지 않는다(docs/17 §51) — 일주마다 늘 같은 내용이라 어느 날짜 보드에도 같은 것을 싣는다.
    """
    return tuple(build_ilju_scenes())


def _with_ilju_scenes(board: DailyFortuneBoard) -> DailyFortuneBoard:
    """보드에 일주 성향 카드를 실은 복사본 — 실패하거나 줄이 없으면 원본 그대로(응답 우선).

    카드(`fortunes`)는 건드리지 않는다. 캐시된 객체를 그대로 물리지 않도록 복사본을 싣는다.
    """
    try:
        scenes = _current_ilju_scenes()
    except Exception:  # noqa: BLE001 — 한마디 조립 실패가 오늘의 운세 전체를 막으면 안 된다
        _logger.exception("daily ilju scene overlay 실패 — 한마디 없이 응답")
        return board
    if not scenes:
        return board
    return board.model_copy(update={"ilju_scenes": [s.model_copy(deep=True) for s in scenes]})


@lru_cache(maxsize=1)
def _current_stem_tips(d: date | None = None) -> tuple[DailyStemTip, ...]:
    """일간 10종의 팁을 현재 사전으로 만든다.

    재물 팁은 날짜와 무관하게 고정이고, 일간 한마디(§43)는 말맛 사전의 그 일간 놀림 줄을 날짜
    서수로 돌린다(일간마다 시작 위치를 하나씩 민다 — 결정론). 날짜가 없으면 한마디 없이 만든다.
    """
    tips: list[DailyStemTip] = []
    for n, stem in enumerate(Stem):
        quips = stem_quips(stem.value) if d is not None else []
        tips.append(DailyStemTip(
            day_stem_ko=STEM_KO[stem], wealth_tip=daily_wealth_tip(stem),
            quip=quips[(d.toordinal() + n) % len(quips)] if d is not None and quips else None,
        ))
    return tuple(tips)


def _with_stem_tips(board: DailyFortuneBoard) -> DailyFortuneBoard:
    """보드에 일간별 고정 팁을 실은 복사본 — 실패하면 원본 그대로(응답 우선).

    카드는 건드리지 않는다.
    """
    try:
        tips = _current_stem_tips(board.fortune_date)
    except Exception:  # noqa: BLE001 — 팁 조립 실패가 오늘의 운세 전체를 막으면 안 된다
        _logger.exception("daily stem tip overlay 실패 — 팁 없이 응답")
        return board
    return board.model_copy(update={"stem_tips": [t.model_copy() for t in tips]})


def _get_board_raw(
    cache: DailyFortuneCache | None, today: date | None = None
) -> DailyFortuneBoard:
    """오늘자 보드 반환 — 캐시 미스면 생성 락 후 lazy 생성.

    락 미획득 시 짧은 재조회 대기, 최종 실패 시 직접 생성(엔진이 결정론이라
    동시 SET 이 일어나도 값은 동일 — 무해).
    """
    d = today or kst_today()
    registry = beta_registry()
    if registry is not None:
        # 베타 배포 — snapshot 이 선택의 SSOT 다. 캐시·락·lazy 생성을 타지 않는다.
        # 이 경로는 즉시 반환하므로 아래 캐시 경로와 변수를 공유하지 않는다 — 공유하면
        # 첫 대입(비-Optional)으로 타입이 좁혀져 캐시의 `| None` 이 어긋난다.
        beta_board, _audit = render_beta(registry, d)
        return beta_board
    if cache is None:                       # legacy 경로는 캐시가 반드시 있어야 한다
        raise RuntimeError("일운 캐시 미설정")
    version = _active_content_version(d)
    board = cache.load_board(d, version)
    if board is not None:
        return board

    token = cache.acquire_lock("generate", d, version, _GENERATE_LOCK_TTL)
    if token is not None:
        try:
            board = cache.load_board(d, version)  # 이중 확인
            if board is None:
                board = _generate(d)
                cache.save_board(d, version, board, board_ttl_seconds(d))
                write_threads_export(board)  # 스레드 업로드용 텍스트 갱신
            return board
        finally:
            cache.release_lock("generate", d, version, token)

    for _ in range(_LOCK_WAIT_RETRIES):  # 락 소유자 완료 대기
        time.sleep(_LOCK_WAIT_INTERVAL)
        board = cache.load_board(d, version)
        if board is not None:
            return board
    board = _generate(d)
    cache.save_board(d, version, board, board_ttl_seconds(d))
    write_threads_export(board)  # 스레드 업로드용 텍스트 갱신
    return board


def get_single(
    cache: DailyFortuneCache | None, ilju_raw: str, today: date | None = None
) -> DailyFortuneSingle | None:
    """일주 단건(메인 카드용) — 표기 무효면 None."""
    ilju = normalize_ilju(ilju_raw)
    if ilju is None:
        return None
    board = get_board(cache, today)
    fortune = next(f for f in board.fortunes if f.ilju == ilju)
    return DailyFortuneSingle(
        fortune_date=board.fortune_date,
        weekday=board.weekday,
        weekday_ko=board.weekday_ko,
        fortune=fortune,
    )
