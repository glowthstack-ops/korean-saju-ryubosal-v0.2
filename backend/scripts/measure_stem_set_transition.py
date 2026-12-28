#!/usr/bin/env python3
"""대운 천간 오행 경계의 교운 가중 차등 — 생애 사건 원장 연 단위 측정 (2026-12-28).

질문: 직업 전환 사건 키(career_change·job_gain·business_start)의 교운 가중 α 를 경계 종류(큰 경계·
작은 경계·같은 오행)로 차등하면, **실제로 직업 사건이 있던 해가 없던 해보다 엔진 순위축(raw_score)
에서 더 위로 오는가**. 판정은 하지 않는다 — 수치만 내고 값·ON/OFF 는 데굴님이 정한다(점수 규칙은
실사례 적중률로 켜고 끈다, 2026-10-15).

모집단: `subject_life_events` 의 직업 사건 행(career_change·job_gain·resignation·business_start).
- 양성 해 = confirmed 행이 있는 해.
- 음성 해 = not_happened 행만 있는 해. `--complete <대상>:<시작>-<끝>` 을 주면 그 대상은 이력이
  빠짐없다고 보고 그 구간에서 confirmed 가 없는 모든 해를 음성으로 센다.
지표:
- 쌍 비교(AUC) — 같은 대상 안의 (양성 해, 음성 해) 쌍 가운데 양성 해의 raw_score 가 더 높은 비율
  (동점 0.5). 0.5 가 우연이다.
- 상위 k 해 — `--complete` 대상의 구간에서 raw_score 상위 k 해 가운데 양성 해의 수.
- 경계 닿음 — 양성·음성 해 가운데 큰 경계·작은 경계의 교운 가중(앞뒤 약 3년)이 닿는 해의 비율.

사용법:
    python scripts/measure_stem_set_transition.py [--complete <id>:<lo>-<hi> ...] [--md 경로]
DSN 은 SAJU_V2_DATABASE_URL(루트 .env 자동 로드). DB 에 쓰지 않는다.
"""

from __future__ import annotations

import argparse
import os
import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import psycopg

_BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_BACKEND / "apps" / "api"))

from saju_api.services.manse_service import calculate  # noqa: E402
from saju_engines.event_engine_v2 import EventEngineV2  # noqa: E402
from saju_engines.event_scoring import (  # noqa: E402
    DAEWOON_TRANSITION_MIN_WEIGHT,
    daewoon_transition_weight,
)
from saju_engines.stem_phase import (  # noqa: E402
    KIND_ELEMENT,
    KIND_SET,
    StemSetTransitionConfig,
    jiao_kinds,
)
from saju_engines.subject_store import SubjectStore  # noqa: E402

_DICTS = _BACKEND / "dictionaries"
_ENV_PATHS = [_BACKEND.parent / ".env", _BACKEND / ".env"]
_LEDGER_KEYS = ("career_change", "job_gain", "resignation", "business_start")
_SCORE_KEYS = frozenset({"career_change", "job_gain", "business_start"})
#: 변형 이름 → (큰 경계, 작은 경계, 같은 오행) α. off 는 차등 없음(기본 α 1.0).
VARIANTS: dict[str, tuple[float, float, float] | None] = {
    "off": None,
    "1.5/1.25/1.0": (1.5, 1.25, 1.0),
    "2.0/1.5/1.0": (2.0, 1.5, 1.0),
    "2.0/1.0/1.0": (2.0, 1.0, 1.0),
    "1.5/1.5/1.0": (1.5, 1.5, 1.0),
    "1.5/1.25/0.5": (1.5, 1.25, 0.5),
    "2.0/1.5/0.5": (2.0, 1.5, 0.5),
    "1.0/1.0/0.5": (1.0, 1.0, 0.5),
}
_TOP_KS = (3, 5)


def _load_env() -> None:
    """루트 .env → 환경 변수(이미 설정된 키는 유지)."""
    for path in _ENV_PATHS:
        if not path.exists():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, _, v = line.partition("=")
            os.environ.setdefault(k.strip(), v.strip().strip("'\""))


@dataclass
class SubjectYears:
    """대상 1명의 직업 사건 해 — 양성(confirmed)·음성(not_happened 또는 빠짐없는 이력의 빈 해)."""

    subject_id: str
    positive: set[int] = field(default_factory=set)
    negative: set[int] = field(default_factory=set)
    complete: tuple[int, int] | None = None


def load_subject_years(dsn: str, complete: dict[str, tuple[int, int]]) -> list[SubjectYears]:
    """원장의 직업 사건 행을 대상별 양성·음성 해로 모은다."""
    sql = (
        "SELECT subject_id, period, outcome FROM subject_life_events "
        "WHERE event_key = ANY(%s) AND outcome IN ('confirmed','not_happened') "
        "ORDER BY subject_id, period"
    )
    by: dict[str, SubjectYears] = {}
    with psycopg.connect(dsn) as conn:
        for sid, period, outcome in conn.execute(sql, (list(_LEDGER_KEYS),)).fetchall():
            sy = by.setdefault(str(sid), SubjectYears(str(sid)))
            year = int(str(period)[:4])
            (sy.positive if outcome == "confirmed" else sy.negative).add(year)
    for sy in by.values():
        span = next((v for k, v in complete.items() if sy.subject_id.startswith(k)), None)
        if span is not None:
            sy.complete = span
            sy.negative |= set(range(span[0], span[1] + 1))
        sy.negative -= sy.positive
    return list(by.values())


def _engine(alphas: tuple[float, float, float] | None) -> EventEngineV2:
    """변형 1개의 엔진 — off 는 차등 없음."""
    if alphas is None:
        return EventEngineV2(_DICTS)
    cfg = StemSetTransitionConfig(
        event_keys=_SCORE_KEYS, alpha={"set": alphas[0], "element": alphas[1], "same": alphas[2]},
    )
    return EventEngineV2(_DICTS, stem_set_transition_config=cfg)


@dataclass
class Tally:
    """변형 1개의 합산."""

    pairs: float = 0.0
    wins: float = 0.0
    top: dict[int, list[int]] = field(default_factory=lambda: {k: [0, 0] for k in _TOP_KS})

    @property
    def auc(self) -> float:
        return self.wins / self.pairs if self.pairs else 0.0


def measure(subjects: list[SubjectYears]) -> tuple[dict[str, Tally], dict[str, list[int]]]:
    """변형별 쌍 비교·상위 k 해 합산과 경계 닿음 집계(양성/음성 × 큰·작은 경계)."""
    engines = {name: _engine(alphas) for name, alphas in VARIANTS.items()}
    tallies = {name: Tally() for name in VARIANTS}
    touch = {"pos": [0, 0, 0], "neg": [0, 0, 0]}  # [해 수, 큰 경계 닿음, 작은 경계 닿음]
    store = SubjectStore()
    for sy in subjects:
        record = store.get(sy.subject_id)
        years = sorted(sy.positive | sy.negative)
        if record is None or not sy.positive or not sy.negative:
            continue
        chart = calculate(record.birth.model_copy(update={"reference_date": date(years[-1], 7, 1)}))
        kinds = jiao_kinds(chart)
        for label, group in (("pos", sy.positive), ("neg", sy.negative)):
            for y in group:
                touch[label][0] += 1
                for col, kind in ((1, KIND_SET), (2, KIND_ELEMENT)):
                    dates = [d for d, k in kinds.items() if k == kind]
                    weight = daewoon_transition_weight(date(y, 7, 1), dates)
                    touch[label][col] += int(weight >= DAEWOON_TRANSITION_MIN_WEIGHT)
        for name, eng in engines.items():
            best: dict[int, float] = dict.fromkeys(years, 0.0)
            for c in eng.score_years(chart, years, today=date(years[-1], 12, 31)):
                if c.event_key.value in _SCORE_KEYS and str(c.period)[:4].isdigit():
                    y = int(str(c.period)[:4])
                    best[y] = max(best.get(y, 0.0), float(c.raw_score))
            tally = tallies[name]
            for p in sy.positive:
                for n in sy.negative:
                    tally.pairs += 1
                    tally.wins += 1.0 if best[p] > best[n] else (0.5 if best[p] == best[n] else 0.0)
            if sy.complete is not None:
                ranked = sorted(years, key=lambda y: (-best[y], y))
                for k in _TOP_KS:
                    tally.top[k][0] += k
                    tally.top[k][1] += len(set(ranked[:k]) & sy.positive)
    return tallies, touch


def render_md(
    tallies: dict[str, Tally], touch: dict[str, list[int]], subjects: list[SubjectYears],
) -> str:
    """측정 결과 표."""
    used = [s for s in subjects if s.positive and s.negative]
    pos, neg = sum(len(s.positive) for s in used), sum(len(s.negative) for s in used)
    lines = [
        "# 대운 천간 오행 경계 교운 가중 차등 — 원장 연 단위 측정",
        "",
        f"대상 {len(used)}명(양성·음성 해가 모두 있는 대상) · 양성 해 {pos} · 음성 해 {neg}.",
        "",
        "| 변형(큰/작은/같은 오행 α) | 쌍 수 | 쌍 비교(AUC) | "
        + " | ".join(f"상위 {k} 해 적중" for k in _TOP_KS) + " |",
        "|---|---|---|" + "---|" * len(_TOP_KS),
    ]
    for name, t in tallies.items():
        tops = " | ".join(f"{t.top[k][1]}/{t.top[k][0]}" for k in _TOP_KS)
        lines.append(f"| {name} | {t.pairs:.0f} | {t.auc:.3f} | {tops} |")
    lines += ["", "| 해 | 수 | 큰 경계 닿음 | 작은 경계 닿음 |", "|---|---|---|---|"]
    for label, name in (("pos", "양성"), ("neg", "음성")):
        n, a, b = touch[label]
        ra, rb = (a / n if n else 0.0), (b / n if n else 0.0)
        lines.append(f"| {name} | {n} | {a} ({ra:.0%}) | {b} ({rb:.0%}) |")
    return "\n".join(lines) + "\n"


def _parse_complete(items: list[str]) -> dict[str, tuple[int, int]]:
    """'<대상 id 접두>:<시작>-<끝>' → {접두: (시작, 끝)}."""
    out: dict[str, tuple[int, int]] = {}
    for item in items:
        sid, _, span = item.partition(":")
        lo, _, hi = span.partition("-")
        out[sid] = (int(lo), int(hi))
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("--complete", action="append", default=[])
    ap.add_argument("--md", default=str(_BACKEND.parent / "var" / "measure_stem_set_transition.md"))
    args = ap.parse_args(argv)
    _load_env()
    dsn = os.environ.get("SAJU_V2_DATABASE_URL")
    if not dsn:
        print("SAJU_V2_DATABASE_URL 미설정", file=sys.stderr)
        return 2
    subjects = load_subject_years(dsn, _parse_complete(args.complete))
    tallies, touch = measure(subjects)
    md = render_md(tallies, touch, subjects)
    Path(args.md).write_text(md, encoding="utf-8")
    print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
