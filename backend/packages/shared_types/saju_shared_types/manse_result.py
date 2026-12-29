"""Top-level engine result (greenfield index §9, codex §16.1).

The full field set is fixed now so the schema is stable; layers not yet
implemented (force/structure/geokguk/yongsin/luck/calibration) are returned as
``None`` placeholders and filled in later phases.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from .amjang import AmjangTenGod
from .analysis import ForceAnalysis
from .calibration import CalibrationQuestionSet
from .hour_unknown import HourUnknownAnalysis
from .luck import LuckCycles
from .pillars import FourPillarsResult
from .sinsal import TraditionalExtras
from .stem_pair_image import StemPairImage
from .structure import GeokgukResult, StructureAnalysis
from .structure_patterns import DetectedPattern
from .time_correction import SolarTermBasis, TimeCorrectionResult
from .yongsin import AggregatedYongsinResult


class EngineMetadata(BaseModel):
    engine_version: str
    ruleset_version: str
    tzdata_version: str | None = None
    solar_terms_version: str | None = None


class ManseV2Result(BaseModel):
    chart_id: str
    input_summary: dict[str, Any] = Field(default_factory=dict)
    time_correction: TimeCorrectionResult | None = None
    solar_term_basis: SolarTermBasis | None = None
    pillars: FourPillarsResult | None = None

    force_analysis: ForceAnalysis | None = None
    structure_analysis: StructureAnalysis | None = None
    geokguk: GeokgukResult | None = None
    yongsin_analysis: AggregatedYongsinResult | None = None
    luck_cycles: LuckCycles | None = None
    calibration: CalibrationQuestionSet | None = None
    traditional_extras: TraditionalExtras | None = None
    #: 출생시간 미상 분석(12시진 후보 비교·범위·경고) — 시간이 있으면 None(2026-10-06).
    hour_unknown: HourUnknownAnalysis | None = None
    #: 원국 구조 배합(상관생재·재다신약·재극인 등) — 만세력 화면 노출용 선별본
    #: (`select_manse_display_patterns`). 길흉 미확정 구조 라벨이며 점수에 관여하지 않는다
    #: (2026-10-17).
    structure_patterns: list[DetectedPattern] | None = None
    #: 암장 십성(암재·암관·암인·암식·암비) — 십성군이 천간(일간 제외)·지지 본기에 없고 지장간
    #: 중기·여기에만 있는 경우의 이름·자리·뜻. 만세력 화면 노출용이며 점수에 관여하지 않는다
    #: (2026-12-29). 시주 미상이면 빈 목록(판정하지 않는다).
    amjang_ten_gods: list[AmjangTenGod] | None = None
    #: 글자 물상(일간 × 상대 글자, 십간론 100칸) — 일간이 연·월·시 천간과 네 지지의 본기를 만나
    #: 이루는 그림의 이름·자리·뜻. 만세력 화면 노출용이며 점수에 관여하지 않는다(2026-12-29).
    #: 시주 미상이면 아는 세 기둥의 글자만 본다.
    stem_pair_images: list[StemPairImage] | None = None

    metadata: EngineMetadata
    trace: dict[str, Any] = Field(default_factory=dict)
