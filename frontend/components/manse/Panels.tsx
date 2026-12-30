"use client";

import { useRouter } from "next/navigation";
import { type ReactNode, useEffect, useMemo, useRef, useState } from "react";
import { Collapsible } from "@/components/layout/Collapsible";
import { InfoTooltip } from "@/components/layout/InfoTooltip";
import { ConsensusBadge, GhostInline, GhostOverlay, hourUnknownOf, isHourUnknown } from "./HourUnknown";
import { FolkCompass, folkDegreeLabel } from "./FolkCompass";
import { fetchLuckMonths, fetchPatternTimeline, fetchSinsalGlossary, type SinsalGlossaryEntry } from "@/lib/api";
import { visibleSinsal } from "@/lib/sinsal-display";
import { ELEMENT_KO, STEM_ELEMENT, elementLabel, elementStyle, ganjiKo } from "@/lib/elements";
import { applyCalibrationToLuckCycles, applyCalibrationToLuckPillars } from "@/lib/luck-calibration";
import {
  JA_HOUR_RULE_DESC, JA_HOUR_RULE_LABEL,
  type CalibrationResult, type JaHourRule, type LuckPillar, type LuckSinsal, type ManseResult,
  type FolkTabooHit, type SamjaeInfo,
  type Profile, type StemPairImageItem, type StructurePatternItem, type PatternTimeline, type PatternTimelineCell, type PatternTimelineRow,
} from "@/lib/types";

// 백엔드 응답에 일부 필드가 없어도(구버전/부분 데이터) 깨지지 않도록 방어.
function ent(obj: Record<string, number> | undefined | null): [string, number][] {
  return Object.entries(obj ?? {});
}

// ISO datetime → "YYYY-MM-DD HH:MM" (T 제거, 분까지만).
function fmtDT(v: unknown): string {
  const s = String(v ?? "");
  const m = s.match(/^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})/);
  return m ? `${m[1]} ${m[2]}` : s;
}

// 숫자를 소수 1자리로 정리(분 단위 보정값 가독성).
function r1(v: unknown): string {
  const n = Number(v);
  return Number.isFinite(n) ? String(Math.round(n * 10) / 10) : String(v ?? "");
}

// 부호 명시(+/−): 가산/감산이 한눈에 보이도록 양수에도 +를 붙인다.
function s1(v: unknown): string {
  const n = Number(v);
  if (!Number.isFinite(n)) return String(v ?? "");
  const r = Math.round(n * 10) / 10;
  return (r > 0 ? "+" : "") + r;
}

// 표준시 offset(분) → "UTC+9시간" / "UTC+5:30".
function fmtOffset(v: unknown): string {
  const n = Number(v);
  if (!Number.isFinite(n)) return String(v ?? "");
  const sign = n >= 0 ? "+" : "-";
  const a = Math.abs(n);
  const h = Math.floor(a / 60);
  const m = a % 60;
  return m ? `UTC${sign}${h}:${String(m).padStart(2, "0")}` : `UTC${sign}${h}시간`;
}

function Card({
  title,
  info,
  action,
  children,
}: {
  title: string;
  info?: string;
  action?: React.ReactNode;
  children: React.ReactNode;
}) {
  return (
    <section className="rounded-lg border bg-white p-4">
      {/* 헤더: 제목은 줄바꿈 금지. action 은 좁은 폭(모바일)에서 제목 아래 한 줄을 통째로 차지하고
          sm 이상에서만 제목 오른쪽에 붙는다 — 제목·컨트롤이 서로 밀어내며 어긋나는 것을 막는다. */}
      <h2 className="mb-2 flex flex-wrap items-center gap-x-3 gap-y-1.5 text-sm font-semibold">
        <span className="flex items-center whitespace-nowrap">
          {title}
          {info && <InfoTooltip text={info} />}
        </span>
        {action && <span className="basis-full font-normal sm:ml-auto sm:basis-auto">{action}</span>}
      </h2>
      {children}
    </section>
  );
}

export function BirthSummaryBar({ result }: { result: ManseResult }) {
  const s = result.input_summary as Record<string, unknown>;
  const cal = s.calendar_type === "lunar" ? "음력" : "양력";
  // 입력 시간은 HH:MM 까지만(초 제거).
  const time = s.birth_time_unknown
    ? "시간 모름"
    : String(s.birth_time ?? "").slice(0, 5);
  const dir = s.daewoon_direction === "forward" ? "순행대운" : s.daewoon_direction === "backward" ? "역행대운" : "";
  const genderKo = s.gender === "male" ? "남성" : s.gender === "female" ? "여성" : "";
  // 항목 단위로만 줄바꿈되도록 각 항목을 nowrap 조각으로 두고 구분점(·)은 조각 사이에만 넣는다.
  // 한 문자열로 이어 붙이면 좁은 폭에서 '순행대/운'처럼 단어 중간이 끊긴다(2026-09-15 데굴님 지적).
  const parts = [
    `(${cal}) ${String(s.birth_date)} ${time}`,
    String(s.birth_place_name),
    [genderKo, dir].filter(Boolean).join(" "),
  ].filter(Boolean);
  return (
    <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 rounded-lg bg-gray-900 p-3 text-sm text-white">
      {parts.map((part, i) => (
        <span key={part} className="flex items-center gap-x-2 whitespace-nowrap">
          {i > 0 && <span className="text-gray-400">·</span>}
          {part}
        </span>
      ))}
    </div>
  );
}

// 최종 계산 시각(진태양시 반영)이 23시대인지 — 이때만 자시 규칙에 따라 일주가 바뀐다.
// (0시대는 두 규칙 모두 그날 일주라 차이가 없다.)
function isLateZiHour(tc: Record<string, unknown>): boolean {
  const m = String(tc.final_chart_datetime ?? "").match(/T(\d{2}):/);
  return m ? Number(m[1]) === 23 : false;
}

export function TrueSolarTimeCard({
  result,
  applyEquationOfTime = true,
  onToggleEquationOfTime,
  jaHourRule = "standard_zi",
  onChangeJaHourRule,
}: {
  result: ManseResult;
  applyEquationOfTime?: boolean;
  onToggleEquationOfTime?: (value: boolean) => void;
  jaHourRule?: JaHourRule;
  onChangeJaHourRule?: (value: JaHourRule) => void;
}) {
  const tc = result.time_correction as Record<string, unknown> | null;
  if (!tc) return null;
  const changed = Boolean(tc.hour_pillar_changed_by_true_solar_time);
  const lateZi = isLateZiHour(tc);
  return (
    <Card
      title="시간 보정 · 진태양시"
      info="태어난 지역의 경도와 균시차를 반영해 실제 태양 위치 기준 시각으로 맞춘 값입니다. 태어난 '시(時)' 기둥을 정확히 정하는 데 씁니다. 자시 규칙은 23시대 출생의 일주를 당일로 볼지 다음 날로 볼지 정합니다."
      action={
        (onToggleEquationOfTime || onChangeJaHourRule) && (
          <span className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-gray-500">
            {onToggleEquationOfTime && (
              <label className="flex items-center gap-1 whitespace-nowrap">
                <input
                  type="checkbox"
                  checked={applyEquationOfTime}
                  onChange={(e) => onToggleEquationOfTime(e.target.checked)}
                />
                균시차 사용
              </label>
            )}
            {onChangeJaHourRule && (
              // 엔진 동작이 두 가지뿐(none은 standard_zi와 동일)이라 체크박스 하나.
              // 해제 = 정자시(기본, 23시부터 다음 날 일주) / 체크 = 야자시·조자시 구분(자정까지 당일 일주).
              <label
                className="flex items-center gap-1 whitespace-nowrap"
                title={JA_HOUR_RULE_DESC.early_late_zi}
              >
                <input
                  type="checkbox"
                  checked={jaHourRule === "early_late_zi"}
                  onChange={(e) => onChangeJaHourRule(e.target.checked ? "early_late_zi" : "standard_zi")}
                />
                {JA_HOUR_RULE_LABEL.early_late_zi}
              </label>
            )}
          </span>
        )
      }
    >
      <ul className="space-y-1 text-xs text-gray-600">
        <li>표준시: {fmtOffset(tc.timezone_offset_minutes)} · 서머타임: {tc.daylight_saving_applied ? "적용" : "미적용"}</li>
        <li>
          경도보정: {s1(tc.longitude_correction_minutes)}분 ·{" "}
          {/* 미사용 시 원값을 밝은 회색(비활성)으로 노출 — 진태양시에만 미반영. */}
          <span className={applyEquationOfTime ? "" : "text-gray-300"}>
            균시차: {s1(tc.equation_of_time_minutes)}분{!applyEquationOfTime && " (미적용)"}
          </span>
        </li>
        <li>진태양시: {fmtDT(tc.true_solar_datetime)}</li>
        <li>
          자시 규칙: {JA_HOUR_RULE_LABEL[jaHourRule]} ({JA_HOUR_RULE_DESC[jaHourRule]})
        </li>
        {lateZi && (
          // 23시대 출생 — 정자시면 다음 날, 야자시·조자시 구분이면 당일 일주. 규칙 선택이 일주를 바꾼다.
          <li className="rounded bg-amber-100 p-1 text-amber-800">
            ⚠ 자시(23시대) 출생: 자시 규칙에 따라 일주가 바뀝니다 — 정자시는 다음 날 일주, 야자시·조자시 구분은 당일 일주
          </li>
        )}
        {changed && (
          <li className="rounded bg-amber-100 p-1 text-amber-800">
            ⚠ 진태양시 적용으로 시주 변경: {String(tc.standard_time_hour_pillar)}(일반시) → {String(tc.true_solar_time_hour_pillar)}(진태양시)
          </li>
        )}
        {Boolean(tc.boundary_sensitive) && tc.alternative_hour_pillar != null && (
          // 시두 경계 ±180초 이내 — 출생기록 2~3분 오차로 시주가 반대편 기둥으로 바뀔 수 있다.
          <li className="rounded bg-orange-100 p-1 text-orange-800">
            ⚠ 시(時) 경계 민감: 경계에서 {Math.abs(Number(tc.hour_boundary_distance_seconds))}초 —
            출생시각이 2~3분만 달라도 시주가 {String(tc.alternative_hour_pillar)}(으)로 바뀔 수 있습니다
          </li>
        )}
      </ul>
    </Card>
  );
}

export function StrengthPanel({ result }: { result: ManseResult }) {
  const st = result.force_analysis.strength;
  const b = st.basis;
  const hu = hourUnknownOf(result);
  const unconfirmed = hu?.unconfirmed.includes("strength_band") ?? false;
  const band = unconfirmed ? (
    <GhostInline label="미확정 · 시주 미상">
      <b>{st.band}</b>
    </GhostInline>
  ) : (
    <b>{st.band}</b>
  );
  return (
    <Card title="신강/신약" info="나(일간)를 돕는 기운과 빼앗는 기운을 견줘 사주가 강한지 약한지 보는 지표입니다. 어떤 기운이 필요한지 가늠하는 출발점이 됩니다.">
      <p className="flex flex-wrap items-center gap-2 text-sm">
        {band}
        <ConsensusBadge hu={hu} item="strength_band" />
        {isHourUnknown(result) && (
          <span className="rounded bg-gray-100 px-1.5 py-0.5 text-[11px] text-gray-600">3기둥 기준</span>
        )}
        {st.borderline && <span className="text-[11px] text-amber-600">경계값</span>}
        {st.element_presence_label && (
          <span className="rounded bg-gray-100 px-1.5 py-0.5 text-[11px] text-gray-600">
            {st.element_presence_label}
          </span>
        )}
        {st.element_balance_status && st.element_balance_status !== "균형" && (
          <span className="rounded bg-amber-50 px-1.5 py-0.5 text-[11px] text-amber-700">
            오행 {st.element_balance_status}
          </span>
        )}
      </p>
      {st.band_note && <p className="mt-1 text-[11px] text-amber-700">{st.band_note}</p>}
      {/* 종격·가종·통관·유통 등 중화/특수 해석 경고(용신 분석 산출). 신약/신강 판정 보조. */}
      {(result.yongsin_analysis.warnings ?? []).map((w) => (
        <p key={w} className="mt-1 rounded bg-violet-50 px-2 py-1 text-[11px] text-violet-700">
          ⚖ {w}
        </p>
      ))}
      {(st.reason ?? []).length > 0 && (
        <ul className="mt-1 list-disc pl-4 text-xs text-gray-600">
          {(st.reason ?? []).map((r) => <li key={r}>{r}</li>)}
        </ul>
      )}
      <p className="mt-1 text-xs text-gray-500">
        득령 {b.deukryeong ? "O" : "X"} · 득지 {b.deukji ? "O" : "X"} · 득세 {b.deukse ? "O" : "X"} · 통근 {b.tonggeun ? "O" : "X"}
      </p>
    </Card>
  );
}

// 오행 막대 색(파스텔 셀과 같은 계열, 막대 가독용으로 한 단계 진하게).
const ELEMENT_BAR: Record<string, string> = {
  "木": "bg-green-400", "火": "bg-rose-400", "土": "bg-amber-400",
  "金": "bg-gray-400", "水": "bg-slate-500",
};

const EXCESS_THRESHOLD = 35; // % 초과 시 '과다'(5개 카테고리 균등 20% 대비, 약 1.75배).
const DEFICIENT_THRESHOLD = 9; // % 미만이면 '부족'(백엔드 판정과 통일). 0%는 '부재'로 별도 표기.

// 기준 점선(플롯 하단 기준 pct% 높이).
function ThresholdLine({ pct, className }: { pct: number; className: string }) {
  return (
    <div
      className={`pointer-events-none absolute inset-x-0 border-t border-dashed ${className}`}
      style={{ bottom: `${pct}%` }}
    />
  );
}

// 과다/부족/없음 배지 — 오행은 범례와 같은 색 칩, 십성은 대표 십성(그룹)명 칩.
function elBadge(e: string) {
  return <span key={e} className={`rounded px-1 ${elementStyle(e)}`}>{elementLabel(e)}</span>;
}
function tgBadge(name: string) {
  return (
    <span key={name} className="rounded border border-indigo-200 bg-indigo-50 px-1 text-indigo-600">{name}</span>
  );
}

// 서브타이틀 행 — 제목 + 과다/부족/없음 배지 + 우측 캡션.
function ChartHeading(
  { title, right, over, weak, absent }:
  { title: string; right: string; over: ReactNode[]; weak: ReactNode[]; absent: ReactNode[] },
) {
  return (
    <div className="mb-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-[10px]">
      <span className="text-xs font-semibold text-gray-700">{title}</span>
      {over.length > 0 && <span className="flex flex-wrap items-center gap-1 text-red-500">과다 {over}</span>}
      {weak.length > 0 && <span className="flex flex-wrap items-center gap-1 text-sky-600">부족 {weak}</span>}
      {absent.length > 0 && <span className="flex flex-wrap items-center gap-1 text-gray-400">없음 {absent}</span>}
      <span className="ml-auto text-gray-400">{right}</span>
    </div>
  );
}

// 세로 막대그래프 — 막대 높이 = 값(%)을 0~100% 축에 매핑. 점선=과다/부족 기준.
function BarChart({ rows }: { rows: { label: string; value: number; color: string }[] }) {
  if (rows.length === 0) return <p className="text-[11px] text-gray-400">해당 없음</p>;
  return (
    <div>
      <div className="relative h-28">
        <ThresholdLine pct={EXCESS_THRESHOLD} className="border-red-400/70" />
        <ThresholdLine pct={DEFICIENT_THRESHOLD} className="border-sky-300" />
        <div className="flex h-full items-stretch gap-1.5">
          {rows.map((r) => (
            <div key={r.label} className="flex h-full min-w-0 flex-1 flex-col items-center justify-end">
              <span className="mb-0.5 text-[10px] tabular-nums text-gray-500">{r.value}%</span>
              <div className={`w-full rounded-t ${r.color}`} style={{ height: `${Math.min(r.value, 100)}%` }} />
            </div>
          ))}
        </div>
      </div>
      <div className="mt-1 flex gap-1.5">
        {rows.map((r) => (
          <span key={r.label} className="min-w-0 flex-1 whitespace-nowrap text-center text-[11px] font-medium text-gray-500">{r.label}</span>
        ))}
      </div>
    </div>
  );
}

// 십성 5그룹(비겁/식상/재성/관성/인성) — 각 그룹 막대 + 하위 십성 비율.
const TEN_GOD_GROUPS = [
  { name: "비겁", members: ["비견", "겁재"] },
  { name: "식상", members: ["식신", "상관"] },
  { name: "재성", members: ["정재", "편재"] },
  { name: "관성", members: ["정관", "편관"] },
  { name: "인성", members: ["정인", "편인"] },
] as const;

function tenGodGroups(data: Record<string, number>) {
  return TEN_GOD_GROUPS.map((g) => {
    const members = g.members
      .map((m) => ({ name: m, value: data[m] ?? 0 }))
      .sort((a, b) => b.value - a.value);
    const total = Math.round(members.reduce((s, m) => s + m.value, 0) * 100) / 100;
    return { name: g.name, total, members };
  }).sort((a, b) => b.total - a.total);
}

function TenGodGroupChart({ data }: { data: Record<string, number> }) {
  const groups = tenGodGroups(data);

  return (
    <div>
      <div className="relative h-28">
        <ThresholdLine pct={EXCESS_THRESHOLD} className="border-red-400/70" />
        <ThresholdLine pct={DEFICIENT_THRESHOLD} className="border-sky-300" />
        <div className="flex h-full items-stretch gap-1.5">
          {groups.map((g) => (
            <div key={g.name} className="flex h-full min-w-0 flex-1 flex-col items-center justify-end">
              <span className="mb-0.5 text-[10px] tabular-nums text-gray-500">{g.total}%</span>
              <div className="w-full rounded-t bg-indigo-400" style={{ height: `${Math.min(g.total, 100)}%` }} />
            </div>
          ))}
        </div>
      </div>
      <div className="mt-1 flex gap-1.5">
        {groups.map((g) => (
          <div key={g.name} className="flex min-w-0 flex-1 flex-col items-center">
            {/* 그룹명: Level 2 */}
            <span className="text-[11px] font-medium text-gray-500">{g.name}</span>
            {/* 하위 십성 상세: Level 3(작고 흐리게 + 간격) */}
            <div className="mt-1 flex flex-col items-center gap-0.5 text-[9px] leading-tight">
              {g.members.map((m) => (
                <span key={m.name} className={m.value > 0 ? "text-gray-400" : "text-gray-300"}>
                  {m.name} {m.value}%
                </span>
              ))}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

// 암장 십성 자리·단계 표기.
const AMJANG_PILLAR_KO: Record<string, string> = { year: "연지", month: "월지", day: "일지", hour: "시지" };
const AMJANG_STAGE_KO: Record<string, string> = { middle: "중기", residual: "여기" };

const DIST_MODES = [
  { key: "raw", label: "사주원국", desc: "지장간 미적용 · 원국 표면 글자 기준" },
  { key: "env", label: "지장간+환경보정", desc: "지장간 반영 · 일간 제외 환경 분포" },
  { key: "season", label: "월령 보정(세력판단용)", desc: "월령 보정 세력(신강약·용신 판단용)" },
] as const;

export function DistributionPanel({ result }: { result: ManseResult }) {
  const fe = result.force_analysis.five_elements;
  const tg = result.force_analysis.ten_gods;
  const amjang = fe.hidden_only_elements ?? [];
  const amjangGods = result.amjang_ten_gods ?? [];
  // 십성 풀이 줄이 이미 보여 주는 글자는 오행 기준 목록에서 뺀다(같은 지장간 글자를 두 번 보이지 않게).
  // 오행 기준 목록의 글자는 한글('갑'), 십성 풀이 줄의 글자는 한자('甲')로 실려 온다 — 둘 다로 견준다.
  const amjangGodStems = new Set(amjangGods.flatMap((a) => [a.stem, ganjiKo(a.stem)]));
  const amjangRest = amjang.flatMap((h) => h.sources).filter((s) => !amjangGodStems.has(s.stem));
  const [mode, setMode] = useState<(typeof DIST_MODES)[number]["key"]>("env");

  // 모드별 데이터 소스(오행/십성).
  const SRC: Record<string, { el: Record<string, number>; tg: Record<string, number> }> = {
    raw: { el: fe.visible_percent, tg: tg.visible_percent },
    env: { el: fe.distribution_environment, tg: tg.distribution },
    season: { el: fe.season_adjusted_element_strength, tg: tg.season_adjusted_ten_god_strength },
  };
  const src = SRC[mode];
  const elRows = ent(src.el).map(([e, v]) => ({
    key: e, label: elementLabel(e), value: v, color: ELEMENT_BAR[e] ?? "bg-gray-300",
  }));
  const desc = DIST_MODES.find((m) => m.key === mode)!.desc;

  // 과다(>35) / 부족(0<v<9) / 없음(0) — 오행은 원소키, 십성은 그룹명 기준.
  const elOver = elRows.filter((r) => r.value > EXCESS_THRESHOLD).map((r) => elBadge(r.key));
  const elWeak = elRows.filter((r) => r.value > 0 && r.value < DEFICIENT_THRESHOLD).map((r) => elBadge(r.key));
  const elAbsent = elRows.filter((r) => r.value <= 0).map((r) => elBadge(r.key));
  const tgGroups = tenGodGroups(src.tg);
  const tgOver = tgGroups.filter((g) => g.total > EXCESS_THRESHOLD).map((g) => tgBadge(g.name));
  const tgWeak = tgGroups.filter((g) => g.total > 0 && g.total < DEFICIENT_THRESHOLD).map((g) => tgBadge(g.name));
  const tgAbsent = tgGroups.filter((g) => g.total <= 0).map((g) => tgBadge(g.name));

  return (
    <Card title="오행 · 십성 분포" info="사주를 이루는 다섯 기운(오행)과 나를 기준으로 한 관계(십성)의 분포입니다. 탭으로 보는 기준(원국 글자 / 지장간 포함 / 계절 반영)을 바꿀 수 있습니다.">
      {isHourUnknown(result) && (
        <p className="mb-2 rounded bg-amber-50 px-2 py-1 text-[11px] text-amber-800">
          부분 확인 · 세 기둥(6글자)에서 보이는 분포예요. 시주에서 보충될 수 있어 &quot;없음&quot;은
          &quot;세 기둥에 없음&quot;으로 읽어 주세요.
        </p>
      )}
      <div className="mb-3 flex flex-wrap gap-1">
        {DIST_MODES.map((m) => (
          <button
            key={m.key}
            onClick={() => setMode(m.key)}
            className={`rounded px-2 py-1 text-[11px] ${
              mode === m.key ? "bg-gray-800 text-white" : "bg-gray-100 text-gray-600 hover:bg-gray-200"
            }`}
          >
            {m.label}
          </button>
        ))}
      </div>
      <p className="text-[11px] text-gray-400">{desc}</p>
      <p className="mb-3 text-[11px] text-gray-400">
        수치 판정 기준: <span className="text-red-500">과다 {EXCESS_THRESHOLD}%이상</span>, <span className="text-sky-600">부족 {DEFICIENT_THRESHOLD}%미만</span>, <span className="text-gray-400">없음 0%</span>
      </p>

      <div className="space-y-3">
        <div>
          <ChartHeading
            title="오행"
            right={mode === "raw" ? "일간 포함" : "일간 제외"}
            over={elOver}
            weak={elWeak}
            absent={elAbsent}
          />
          <BarChart rows={elRows} />
        </div>
        <div>
          <ChartHeading title="십성" right="일간 제외" over={tgOver} weak={tgWeak} absent={tgAbsent} />
          <TenGodGroupChart data={src.tg} />
        </div>
        {/* 암장(2026-12-29 한 블록으로 합침 — 데굴님 "두 개가 겹치는 것 같은데?"): 종전 '암장'(오행 기준)과
            '암장 십성'이 같은 지장간 글자를 두 번 보여 줬다. 십성 풀이가 있는 글자는 이름·자리·오행·십성·풀이를
            한 줄 묶음으로, 풀이가 없는 글자(시주 미상·구버전 응답)는 종전처럼 자리·오행·십성만 보인다. */}
        {(amjangGods.length > 0 || amjangRest.length > 0) && (
          <div className="text-[11px] text-gray-500">
            <div className="text-[11px]">
              <span className="font-semibold text-gray-700">암장</span>
              <span className="text-gray-400"> - 천간·지지 본기에 없고 지장간에만 있음</span>
            </div>
            {/* 머리말(암장) 아래 딸린 항목임이 보이고 항목끼리도 갈리게, 항목마다 옅은 상자를 둔다
                (암장이 여럿인 명식에서 줄이 이어져 보이던 문제) — 항목 이름은 머리말보다 한 단계 가볍게. */}
            <ul className="mt-1 space-y-1">
              {amjangGods.map((a, i) => (
                <li key={`g${i}`} className="rounded border border-gray-200 bg-gray-50 px-2 py-1.5">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="font-medium text-gray-600">
                      {a.name}({a.hanja})
                    </span>
                    <span className="text-gray-600">
                      {a.hosts
                        .map((h) => `${h.branch}(${AMJANG_PILLAR_KO[h.pillar] ?? h.pillar}) ${AMJANG_STAGE_KO[h.stage] ?? h.stage}`)
                        .join(" · ")}{" "}
                      {a.stem}
                    </span>
                    {/* 오행: 사주 원국 범례와 동일한 색 배지 */}
                    <span className={`rounded px-1.5 py-0.5 ${elementStyle(STEM_ELEMENT[a.stem])}`}>
                      {elementLabel(STEM_ELEMENT[a.stem])}
                    </span>
                    {/* 십성: 십성 그래프 과다/부족 표시와 동일한 단일 컬러 칩 */}
                    {tgBadge(a.ten_god)}
                  </div>
                  <p className="mt-0.5 leading-relaxed text-gray-600">{a.text}</p>
                  {a.partner_text && <p className="mt-0.5 leading-relaxed text-gray-600">{a.partner_text}</p>}
                </li>
              ))}
              {amjangRest.map((s, i) => (
                <li key={`r${i}`} className="flex flex-wrap items-center gap-1.5 rounded border border-gray-200 bg-gray-50 px-2 py-1">
                  <span className="text-gray-600">{s.position} {s.stage} {s.stem}</span>
                  <span className={`rounded px-1.5 py-0.5 ${elementStyle(s.element)}`}>
                    {elementLabel(s.element)}
                  </span>
                  {tgBadge(s.ten_god)}
                </li>
              ))}
            </ul>
            <div className="mt-0.5 text-gray-400">표면에 안 드러나 작동력 낮음</div>
          </div>
        )}
      </div>
    </Card>
  );
}

// 성패 등급 → 배지 색(내부 점수 대신 한글 라벨만 노출).
const SF_BADGE: Record<string, string> = {
  complete_success: "bg-green-100 text-green-700",
  partial_success: "bg-green-100 text-green-700",
  mixed: "bg-amber-100 text-amber-700",
  failure_with_rescue: "bg-red-100 text-red-600",
  clear_failure: "bg-red-100 text-red-600",
  severe_muddiness: "bg-red-100 text-red-600",
};
// 특수격 타입 → 한글(내부 코드 dominant/follow 숨김).
const SPECIAL_TYPE_KO: Record<string, string> = { dominant: "전왕·일행득기", follow: "종격", transform: "화기격" };

export function GeokgukPanel({ result }: { result: ManseResult }) {
  const g = result.geokguk as Record<string, unknown>;
  const e = g.evaluation as Record<string, unknown> | null | undefined;
  const candidates = (g.candidates as Array<Record<string, unknown>> | undefined) ?? [];
  const special = g.special_pattern as Record<string, unknown> | null | undefined;
  // C1-c C안(2026-10-08): 종격 두 기준(격국 신호 vs 용신 검출)이 어긋난 명식에만 안내(판정 통일 아님).
  const fc = g.follow_consistency as Record<string, unknown> | null | undefined;
  const aux = (g.auxiliary_structures as string[] | undefined) ?? [];
  // 병은 코드 대신 한글 근거(evidence)+구제 여부로 표시.
  // active=false 항목은 병으로 세지 않는다(2026-12-29): tier 'minor' = 약한 요인(월지 해·자형),
  // 'note' = 참고 표지(시지와의 요충·떨어진 자리의 형·풀린 자형).
  const allFailures = (e?.failures as Array<Record<string, unknown>> | undefined) ?? [];
  const failures = allFailures.filter((f) => f.active);
  const failureMinor = allFailures.filter((f) => !f.active && f.tier === "minor");
  const failureNotes = allFailures.filter((f) => !f.active && f.tier !== "minor");
  const failureDetail = (f: Record<string, unknown>) =>
    `${String(f.evidence)}${f.rescue_evidence ? ` — ${String(f.rescue_evidence)}` : ""}`;
  const sfGrade = String(e?.success_failure_grade ?? "");
  // 특수격으로 치환된 명식의 성패 평가는 밀려난 정격 후보를 잰 값이다 — 무엇을 잰 값인지 밝힌다.
  const sfBasis = special?.override && special.jeonggyeok ? `정격 ${String(special.jeonggyeok)} 기준: ` : "";
  // 전왕 신호 가운데 인성이 압도한 구조(종강격)는 일행득기와 따로 부른다.
  const specialTypeKo =
    special?.type === "dominant" && special.dominant_kind === "resource"
      ? "종강"
      : (SPECIAL_TYPE_KO[String(special?.type)] ?? "특수격");
  const hu = hourUnknownOf(result);
  const geokUnconfirmed = hu?.unconfirmed.includes("geokguk") ?? false;
  const mainName = geokUnconfirmed ? (
    <GhostInline label="미확정 · 시주 미상">
      <b>{String(g.main_structure)}</b>
    </GhostInline>
  ) : (
    <b>{String(g.main_structure)}</b>
  );
  return (
    <Card title="격국" info="월(月)을 중심으로 본 사주의 큰 틀로, 직업·사회적 역할의 성향을 읽는 데 씁니다. 용신 판단의 참고이며 이것만으로 용신을 정하지는 않습니다.">
      <p className="flex flex-wrap items-center gap-2 text-sm">
        {mainName}
        <ConsensusBadge hu={hu} item="geokguk" />
        {e && (
          <span className={`rounded px-1.5 py-0.5 text-[11px] ${SF_BADGE[sfGrade] ?? "bg-gray-100 text-gray-600"}`}>
            {sfBasis}{String(e.success_failure_label)}
          </span>
        )}
      </p>
      {special && (
        <div className="mt-1.5 rounded border border-violet-200 bg-violet-50 p-2 text-xs text-violet-700">
          <b>{special.override ? "특수격: " : "특수격 가능성: "}{String(special.name)}</b>
          <span className="text-violet-500"> ({specialTypeKo})</span>
          <div className="text-violet-500">
            {String(special.reason)}
            {special.override ? ` — 정격(${String(special.jeonggyeok)})과 병행 해석` : " — 정격과 병행 검토"}
          </div>
        </div>
      )}
      {fc && fc.status === "mismatch" && (
        <div className="mt-1.5 rounded border border-amber-200 bg-amber-50 p-2 text-xs text-amber-800">
          <b>종격 판단이 기준에 따라 다릅니다.</b>
          <div className="mt-0.5 text-amber-700">
            격국 기준: {String(fc.geokguk_label)} · 용신 기준: {String(fc.yongsin_label)}
          </div>
          <div className="text-amber-600">{String(fc.note)}</div>
        </div>
      )}
      {e && (
        <div className="mt-1.5 space-y-1 text-xs text-gray-600">
          <div>{String(e.social_expression)}</div>
          <div className="text-gray-500">{String(e.clarity_policy)}</div>
          {failures.length > 0 && (
            <div className="text-amber-700">
              {sfBasis ? "정격 기준 " : ""}격을 흔드는 요인(병): {failures.map((f) => `${String(f.evidence)}${f.rescued ? "(구제 있음)" : "(구제 없음)"}`).join(" · ")}
            </div>
          )}
          {failureMinor.length > 0 && (
            <div className="text-amber-600">
              약한 요인: {failureMinor.map(failureDetail).join(" · ")}
            </div>
          )}
          {failureNotes.length > 0 && (
            <div className="text-gray-500">
              참고(병으로 세지 않음): {failureNotes.map(failureDetail).join(" · ")}
            </div>
          )}
        </div>
      )}
      {aux.length > 0 && (
        <ul className="mt-1 list-disc pl-4 text-xs text-gray-500">
          {aux.map((a) => <li key={a}>{a}</li>)}
        </ul>
      )}
      {candidates.length > 1 && (
        <Collapsible title="격 후보" className="mt-2">
          <ul className="space-y-0.5 text-gray-500">
            {candidates.map((c, i) => (
              <li key={i} className={i === 0 ? "text-gray-700" : ""}>
                {String(c.name)}<span className="text-gray-400"> · {String(c.source)}</span>
                {c.revealed ? <span className="ml-1 text-emerald-600">투간</span> : null}
                <span className="ml-1 text-gray-400">{i === 0 ? "주격" : "보조"}</span>
              </li>
            ))}
          </ul>
        </Collapsible>
      )}
    </Card>
  );
}

// 관계 표기 라벨(합충형파해). 천간/지지 구분은 정렬 순서로 처리.
const REL_LABEL: Record<string, string> = {
  stem_combination: "합", six_combination: "합", three_harmony: "삼합",
  half_harmony: "반합", directional: "방합", clash: "충",
  punishment: "형", self_punishment: "형", break: "파", harm: "해",
  hidden_stem_combination: "암합", hidden_hidden_combination: "지장간합",
};
// 지장간 기반 관계(암합·지장간합)는 보조 신호 — 다이어그램에서 제외하고
// '원국 구조 상세' 목록에만 표기(자합은 동일 기둥이라 화살표 도식 자체가 불가).
const DIAGRAM_EXCLUDE = new Set(["hidden_stem_combination", "hidden_hidden_combination"]);
// 두 자리 관계의 거리 표기(백엔드 StructuralInteraction.gap) — 붙은 관계(adjacent)는 표기하지 않는다.
// 천간의 월간–시간은 사이에 일간만 있어 백엔드가 붙은 것으로 준다.
const GAP_LABEL: Record<string, string> = { skip: "한 칸 건넘", far: "멀리 떨어짐" };
// 컬럼 배치 순서 — 상단 사주 명식과 동일하게 시·일·월·년(좌→우).
const COL_ORDER = ["hour", "day", "month", "year"] as const;

// 천을귀인(일간 → 해당 지지) fallback — 백엔드 sinsal_catalog.CHEONEUL과 동일.
// 응답에 cheoneul_targets가 있으면 그 값을 우선 사용(구버전 응답 대비 표만 유지).
const CHEONEUL: Record<string, string[]> = {
  "甲": ["丑", "未"], "戊": ["丑", "未"], "庚": ["丑", "未"],
  "乙": ["子", "申"], "己": ["子", "申"],
  "丙": ["亥", "酉"], "丁": ["亥", "酉"],
  "辛": ["寅", "午"],
  "壬": ["卯", "巳"], "癸": ["卯", "巳"],
};
const POS_KO: Record<string, string> = { hour: "시", day: "일", month: "월", year: "년" };

// 하단 텍스트 나열용 항목명(병존·간여지동 포함). 충은 scope로 천간/지지 구분.
function itemLabel(item: Record<string, unknown>): string {
  const rt = String(item.relation_type);
  const scope = String(item.scope);
  switch (rt) {
    case "stem_combination": return "천간합";
    case "six_combination": return "육합";
    case "three_harmony": return "삼합";
    case "half_harmony": return "반합";
    case "directional": return "방합";
    case "clash": return scope === "stem" ? "천간충" : "지지충";
    case "punishment": {
      // notes(삼형/무례지형)를 라벨로 흡수해 종류별로 세분화.
      const notes = (item.notes as string[] | undefined) ?? [];
      if (notes.includes("삼형")) return "삼형";
      if (notes.includes("무례지형")) return "무례지형";
      return "형";
    }
    case "self_punishment": return "자형";
    case "break": return "파";
    case "harm": return "해";
    case "hidden_stem_combination": return "암합";
    case "hidden_hidden_combination": return "지장간합";
    case "stem_duplication": return "천간 병존";
    case "branch_duplication": return "지지 병존";
    case "gan_yeo_ji_dong": return "간여지동";
    // 표에 없는 종류는 원값(영문 코드) 대신 관계 라벨 표 → 일반 라벨 순으로 대체한다.
    default: return REL_LABEL[rt] ?? "관계";
  }
}

// 하단 목록 정렬: 천간 항목 먼저, 이어서 지지 항목.
function itemOrder(item: Record<string, unknown>): number {
  const rt = String(item.relation_type);
  const scope = String(item.scope);
  if (rt === "stem_combination") return 0; // 천간합
  if (rt === "clash" && scope === "stem") return 1; // 천간충
  if (rt === "stem_duplication") return 2; // 천간 병존
  if (["six_combination", "three_harmony", "half_harmony", "directional"].includes(rt)) return 10; // 지지합
  if (rt === "clash") return 11; // 지지충
  if (rt === "hidden_stem_combination") return 20; // 암합(보조)
  if (rt === "hidden_hidden_combination") return 21; // 지장간합(보조)
  if (rt === "punishment" || rt === "self_punishment") return 12; // 지지형
  if (rt === "break") return 13; // 지지파
  if (rt === "harm") return 14; // 지지해
  if (rt === "branch_duplication") return 15; // 지지 병존
  if (rt === "gan_yeo_ji_dong") return 20; // 간여지동(천간·지지 동일 오행)
  return 99;
}

// 자리(positions)를 사주 원국 순서(시·일·월·년)로 정렬.
function sortedPositions(item: Record<string, unknown>): string[] {
  return ((item.positions as string[]) ?? [])
    .slice()
    .sort((a, b) => COL_ORDER.indexOf(a as typeof COL_ORDER[number]) - COL_ORDER.indexOf(b as typeof COL_ORDER[number]));
}

// "자형: 亥亥 (일·월) · 무례지형" 형태 한 줄. 간여지동은 오행을 함께 표기.
function itemLine(item: Record<string, unknown>, pillars: Pillars): string {
  const scope = String(item.scope);
  const ordered = sortedPositions(item);
  // 한자도 자리 순서(시·일·월·년)에 맞춰, 그 자리의 실제 간지로 표기.
  // 천간·지지 관계는 위치로 읽고, pillar 관계(간여지동)는 멤버(천간+지지) 그대로.
  const chars = (scope === "stem" || scope === "branch")
    ? ordered.map((p) => posChar(pillars, p, scope)).join("")
    : ((item.members as string[]) ?? []).join("");
  // 간여지동은 오행이 핵심 → "간여지동: 庚申(연주, 오행: 금)" 전용 포맷.
  if (String(item.relation_type) === "gan_yeo_ji_dong") {
    const posJu = ordered.map((p) => `${POS_KO[p] ?? p}주`).join("·");
    const els = [...new Set((item.affected_elements as string[] | undefined) ?? [])]
      .map((e) => ELEMENT_KO[e] ?? e)
      .join("·");
    return `${itemLabel(item)}: ${chars}(${posJu}${els ? `, 오행: ${els}` : ""})`;
  }
  const pos = ordered.map((p) => POS_KO[p] ?? p).join("·");
  // 암합·지장간합은 "丁 × 亥중壬" 형태로 풀어 표기(내부 표기 "亥:壬" 노출 방지).
  if (scope === "hidden_stem") {
    const readable = ((item.members as string[]) ?? [])
      .map((m) => m.replace(":", "중"))
      .join(" × ");
    return `${itemLabel(item)}: ${readable}${pos ? ` (${pos})` : ""}`;
  }
  const gap = GAP_LABEL[String(item.gap ?? "")];
  return `${itemLabel(item)}: ${chars}${pos ? ` (${pos})` : ""}${gap ? ` · ${gap}` : ""}`;
}

// 표시 순서: 천간합 → 천간충 → 지지합 → 지지충 → 지지형 → 지지파 → 지지해.
function relOrder(i: Record<string, unknown>): number {
  const rt = String(i.relation_type);
  const scope = String(i.scope);
  if (rt === "stem_combination") return 0; // 천간합
  if (rt === "clash" && scope === "stem") return 1; // 천간충
  if (["six_combination", "three_harmony", "half_harmony", "directional"].includes(rt)) return 2; // 지지합
  if (rt === "clash") return 3; // 지지충
  if (rt === "punishment" || rt === "self_punishment") return 4; // 지지형
  if (rt === "break") return 5; // 지지파
  if (rt === "harm") return 6; // 지지해
  return 9;
}

type Pillars = ManseResult["pillars"];

// 멤버 배열 순서가 아니라 '그 자리의 실제 간지'를 쓴다(삼합·삼형 정합성 보장).
function posChar(pillars: Pillars, pos: string, scope: string): string {
  const p = (pillars as unknown as Record<string, { stem: string; branch: string } | null>)[pos];
  if (!p) return "";
  return scope === "stem" ? p.stem : p.branch;
}

// 박스 폭(px) — 라인이 박스 안쪽 가장자리에서 시작/끝나도록 계산에 사용.
const BOX_W = 44;
const BOX_HALF = BOX_W / 2;
const ARROW_GAP = 4; // 화살촉과 박스 사이 여백(px).
// 4분할 컬럼 중심 위치(%) — 상단 명식의 시·일·월·년 컬럼 중심과 동일.
const colCenter = (i: number) => (i + 0.5) * 25;

// 관여 위치를 시·일·월·년 컬럼 중심에 배치하고, 박스 안쪽 가장자리끼리 화살표로 잇는다.
function InteractionRow({ item, pillars }: { item: Record<string, unknown>; pillars: Pillars }) {
  const scope = String(item.scope);
  const positions = (item.positions as string[]) ?? [];
  // 떨어진 관계는 라벨 옆에 거리를 적는다(백엔드 gap — 붙은 관계는 그대로).
  const gap = GAP_LABEL[String(item.gap ?? "")];
  const label = (REL_LABEL[String(item.relation_type)] ?? "관계") + (gap ? ` · ${gap}` : "");
  const cols = [...new Set(positions.map((p) => COL_ORDER.indexOf(p as typeof COL_ORDER[number])))]
    .filter((c) => c >= 0)
    .sort((a, b) => a - b);
  if (cols.length === 0) return null;
  const lo = cols[0];
  const hi = cols[cols.length - 1];
  return (
    <div className="relative h-10">
      {/* 연결선 + 양끝 화살촉 + 라벨: 두 박스의 안쪽 가장자리 사이만 잇는다. */}
      {hi > lo && (
        <div
          className="absolute top-1/2 flex -translate-y-1/2 items-center"
          style={{
            left: `calc(${colCenter(lo)}% + ${BOX_HALF + ARROW_GAP}px)`,
            width: `calc(${colCenter(hi) - colCenter(lo)}% - ${BOX_W + ARROW_GAP * 2}px)`,
          }}
        >
          <span className="h-0 w-0 border-y-4 border-r-[6px] border-y-transparent border-r-gray-400" />
          <span className="h-px flex-1 bg-gray-300" />
          <span className="px-1 text-[11px] font-medium leading-none text-gray-900">{label}</span>
          <span className="h-px flex-1 bg-gray-300" />
          <span className="h-0 w-0 border-y-4 border-l-[6px] border-y-transparent border-l-gray-400" />
        </div>
      )}
      {/* 위치별 간지 박스 — 한글 독음은 한자 우측에 병기. */}
      {positions.map((pos) => {
        const c = COL_ORDER.indexOf(pos as typeof COL_ORDER[number]);
        if (c < 0) return null;
        const ch = posChar(pillars, pos, scope);
        return (
          <span
            key={pos}
            style={{ left: `${colCenter(c)}%`, width: `${BOX_W}px` }}
            className="absolute top-1/2 z-10 -translate-x-1/2 -translate-y-1/2 rounded border border-gray-300 bg-white py-0.5 text-center leading-none"
          >
            <span className="text-sm font-semibold">{ch}</span>
            <span className="text-[10px] text-gray-400">{ganjiKo(ch)}</span>
          </span>
        );
      })}
    </div>
  );
}

// 원국 구조 배합 한 줄 — "상관생재(傷官生財) — 설명 (별칭: 재파인)". 설명은 백엔드 llm_tag 에서
// "이름: " 접두를 떼어 쓴다(사전 문구가 SSOT, 프론트 즉석 작문 없음). 강도 숫자·길흉은 표기하지 않는다.
function patternLine(p: StructurePatternItem): string {
  const desc = p.llm_tag.replace(/^[^:]+:\s*/, "");
  const alias = p.aliases.length ? ` (별칭: ${p.aliases.join("·")})` : "";
  const basis = p.basis_note ? ` · ${p.basis_note}` : "";
  // 구조를 이루는 두 십성 글자가 놓인 자리(백엔드 계산값) — 성립 조건이 아니라 붙어 있는지 떨어져 있는지의 표기다.
  const place = p.position_note ? ` · 자리: ${p.position_note}` : "";
  // 오행 구조는 이 명식에서 그 오행이 어느 십성인지 함께 적는다(백엔드 계산값).
  const chart = p.chart_note ? ` (이 명식: ${p.chart_note})` : "";
  return `${p.name_ko}(${p.name_hanja}) — ${desc}${chart}${alias}${basis}${place}`;
}

// 글자 물상 한 칸의 자리 표기 — "연간 庚 · 연지 申의 본기 庚" 꼴(천간 → 지지 본기). 백엔드 프롬프트 줄과 같은 꼴.
const STEM_PAIR_PILLAR_KO: Record<string, string> = { year: "연", month: "월", day: "일", hour: "시" };
function stemPairSpot(it: StemPairImageItem): string {
  const stems = it.spots.filter((s) => s.kind === "stem").map((s) => `${STEM_PAIR_PILLAR_KO[s.pillar] ?? s.pillar}간`);
  const mains = it.spots.filter((s) => s.kind === "main").map((s) => `${STEM_PAIR_PILLAR_KO[s.pillar] ?? s.pillar}지 ${s.branch ?? ""}`);
  const parts: string[] = [];
  if (stems.length > 0) parts.push(`${stems.join("·")} ${it.other}`);
  if (mains.length > 0) parts.push(`${mains.join("·")}의 본기 ${it.other}`);
  return parts.join(" · ");
}

export function StructurePanel({ result }: { result: ManseResult }) {
  const patterns = result.structure_patterns ?? [];
  const stemPairs = result.stem_pair_images ?? [];
  const hourUnknown = isHourUnknown(result);
  const hu = hourUnknownOf(result);
  // 시주 미상: 백엔드가 '후보 전부 일치' 배합만 남긴다. 갈리는 배합은 이름만 흐리게 두고 레이어로 덮는다.
  const differPatterns = hourUnknown ? (hu?.structure_patterns?.values ?? []) : [];
  const pillars = result.pillars;
  const items = [...result.structure_analysis.interactions].sort(
    (a, b) => relOrder(a) - relOrder(b),
  );
  // 다이어그램은 본 신호(합충형파해)만 — 지장간 보조 신호는 상세 목록에서 확인.
  const diagramItems = items.filter((i) => !DIAGRAM_EXCLUDE.has(String(i.relation_type)));
  // 병존·간여지동 등은 다이어그램에 안 나오므로 하단 텍스트 목록에 합쳐서 누락 방지.
  // 정렬: 천간 항목 → 지지 항목.
  const amplifiers = result.structure_analysis.amplifiers ?? [];
  const allItems = [...items, ...amplifiers].sort((a, b) => itemOrder(a) - itemOrder(b));
  // 판정에 쓰지 않는 반합(떨어져 있고 그 오행이 천간에 없음) — 상세 목록 끝에 표기와 함께 싣는다.
  const weakItems = result.structure_analysis.weak_interactions ?? [];
  const gm = result.structure_analysis.gongmang as Record<string, unknown> | null;
  const dayVoid = (gm?.day_basis_empty_branches as string[] | undefined) ?? [];
  // 년 기준 공망은 표시하지 않는다(2026-11-12 데굴님: 연주·일주 병용 기준은 일주만 인정).
  // 천을귀인(일간 기준 지지) · 월령 — 공망과 함께 하단에 참고 표기.
  // 백엔드 산출값(cheoneul_targets) 우선, 없으면(구버전 응답) 로컬 표 fallback.
  const cheoneul =
    result.traditional_extras?.sinsal?.cheoneul_targets
    ?? CHEONEUL[pillars.day_master]
    ?? [];
  // 월령 대표 글자 = 월지의 정기(본기) 지장간. (월지 자체가 아님)
  const monthHidden = pillars.month.hidden_stems ?? [];
  const wolryeongStem = (monthHidden.find((h) => h.type === "main") ?? monthHidden[0])?.stem
    ?? pillars.month.branch;
  const withKo = (chars: string[]) => chars.map((c) => `${c}(${ganjiKo(c)})`).join(" · ");
  return (
    <div className="space-y-2">
      {/* px-0: 상단 명식과 좌우 폭을 맞춰 컬럼이 수직 정렬되도록. */}
      <section className="rounded-lg border bg-white py-3">
        {diagramItems.length === 0 ? (
          <p className="px-4 text-xs text-gray-400">특이 관계 없음</p>
        ) : (
          // 컬럼 머리글(시·일·월·년)은 상단 명식 기준이라 생략.
          <div className="space-y-1">
            {diagramItems.map((i, idx) => <InteractionRow key={idx} item={i} pillars={pillars} />)}
          </div>
        )}
      {/* 구조 항목 전체 텍스트 나열(병존·간여지동·공망 포함) — 기본 접힘. 카드 하단에 두어
          격 후보·대운 상세 정리와 위치를 통일(2026-09-22 데굴님 지시). */}
      <Collapsible title="원국 구조 상세" className="mx-4 mt-3">
        <ul className="space-y-0.5">
          {allItems.length === 0 && weakItems.length === 0 && (
            <li className="text-gray-400">합·충·형·파·해·병존 등 특이 항목 없음</li>
          )}
          {allItems.map((it, idx) => <li key={idx}>{itemLine(it, pillars)}</li>)}
          {weakItems.map((it, idx) => (
            <li key={`weak-${idx}`} className="text-gray-400">{itemLine(it, pillars)} · 힘 약함</li>
          ))}
        </ul>
        {weakItems.length > 0 && (
          <div className="mt-0.5 text-gray-400">
            &lsquo;힘 약함&rsquo;은 두 글자가 떨어져 있고 그 오행이 천간에도 없어 합의 작용으로 세지 않은 반합입니다.
          </div>
        )}
        {[...allItems, ...weakItems].some((it) => GAP_LABEL[String(it.gap ?? "")]) && (
          <div className="mt-0.5 text-gray-400">
            &lsquo;한 칸 건넘&rsquo;·&lsquo;멀리 떨어짐&rsquo;은 두 글자가 붙어 있지 않다는 표기입니다. 붙은 관계보다 작용이 가볍습니다.
          </div>
        )}
        {/* 구조 배합(십성·오행 배합) — 백엔드 선별본 그대로, 강도 내림차순·상한 없음(2026-10-17 데굴님 승인). */}
        {(patterns.length > 0 || hourUnknown) && (
          <div className="mt-1.5 border-t border-gray-200 pt-1.5">
            <div className="mb-0.5 flex items-center gap-2 font-bold text-gray-700">
              <span className="flex items-center">
                구조 배합
                <InfoTooltip text="원국에서 성립하는 십성·오행 배합의 구조 이름입니다. 흐름의 형태를 이름 붙인 것이지 길흉 판정이 아니며, 실제 작용은 용신과 운의 흐름과 함께 봅니다." />
              </span>
              <ConsensusBadge hu={hu} item="structure_patterns" />
            </div>
            {patterns.length > 0 && (
              <ul className="space-y-0.5">
                {patterns.map((p) => <li key={p.pattern_id}>{patternLine(p)}</li>)}
              </ul>
            )}
            {/* 시주 미상 — 후보에 따라 갈리는 배합은 확정하지 않는다(정책: 미상≠없음, 고스트 레이어로 영역 유지). */}
            {hourUnknown && differPatterns.length > 0 && (
              <GhostOverlay
                className="mt-1"
                label="미확정 · 시주 미상"
                sub={`출생시각에 따라 갈림: ${differPatterns.slice(0, 6).join(" / ")}${differPatterns.length > 6 ? ` 외 ${differPatterns.length - 6}종` : ""}`}
              >
                <ul className="space-y-0.5">
                  {differPatterns.map((n) => <li key={n}>{n} — 후보 시진 일부에서만 성립</li>)}
                </ul>
              </GhostOverlay>
            )}
            {hourUnknown && patterns.length === 0 && differPatterns.length === 0 && (
              <GhostOverlay className="mt-1" label="산출 불가" sub="시주 미상 · 후보 전부에서 성립하는 배합 없음">
                <ul className="space-y-0.5">
                  <li>상관생재(傷官生財) — 표현·기획이 수익으로 연결되는 구조</li>
                </ul>
              </GhostOverlay>
            )}
          </div>
        )}
        {/* 글자 물상(2026-12-29) — 일간이 연·월·시 천간과 지지의 본기를 만나 이루는 그림의 이름(십간론).
            구조 배합과 달리 세력을 보지 않고 글자가 만난 모양만 이름 붙인 것이라 따로 묶는다.
            천간에 드러난 칸과 지지에 숨은 칸을 갈라 적는다(백엔드 tier_label). 辰·戌·丑·未의 본기는 칸을 만들지 않는다. */}
        {stemPairs.length > 0 && (
          <div className="mt-1.5 border-t border-gray-200 pt-1.5">
            <div className="mb-0.5 flex items-center font-bold text-gray-700">
              글자 물상(일간 기준)
              <InfoTooltip text="일간이 원국의 다른 글자(연·월·시 천간, 지지의 본기)와 만나 이루는 그림에 붙은 이름입니다. 그 글자가 천간에 드러나 있으면 겉으로 보이는 그림이고, 지지에만 숨어 있으면 속에 깔린 그림입니다. 辰·戌·丑·未의 본기는 다른 오행을 품은 흙이라 세지 않습니다. 두 글자가 만난 모양을 가리킬 뿐 길흉 판정이 아니며, 실제 작용은 용신과 세력, 운의 흐름과 함께 봅니다." />
            </div>
            <ul className="space-y-0.5">
              {stemPairs.map((it) => (
                <li key={it.other}>
                  {it.name}({it.hanja}) — {stemPairSpot(it)}({it.ten_god})
                  {it.tier_label ? <span className={it.exposed === false ? "text-gray-400" : "text-gray-600"}> · {it.tier_label}</span> : null}
                  : {it.text}
                  {it.note ? ` ${it.note}` : ""}
                </li>
              ))}
            </ul>
            {hourUnknown && (
              <div className="mt-0.5 text-gray-400">시주 미상 — 연·월·일 세 기둥의 글자만 본 것입니다.</div>
            )}
          </div>
        )}
        <div className="mt-1.5 space-y-1 border-t border-gray-200 pt-1.5">
          {gm && (
            <div>
              <span className="mr-2 font-bold text-gray-700">공망</span>
              일 기준: {dayVoid.join("") || "없음"}
            </div>
          )}
          <div>
            <span className="mr-2 font-bold text-gray-700">천을귀인</span>
            {cheoneul.length ? withKo(cheoneul) : "없음"}
          </div>
          <div>
            <span className="mr-2 font-bold text-gray-700">월령</span>
            {withKo([wolryeongStem])}
            <span className="ml-1 text-gray-400">
              · 월지 {pillars.month.branch}({ganjiKo(pillars.month.branch)}) 정기
            </span>
          </div>
        </div>
      </Collapsible>
      </section>
    </div>
  );
}

export function SinsalPanel({ result }: { result: ManseResult }) {
  const sinsal = visibleSinsal(result.traditional_extras?.sinsal?.full_list ?? []);
  // 시주·일주·월주·연주 — 상단 명식과 동일한 순서로 자리별 박스 구분.
  const cols: [("hour" | "day" | "month" | "year"), string][] = [
    ["hour", "시주"], ["day", "일주"], ["month", "월주"], ["year", "연주"],
  ];
  // 신살 풀이(2026-11-28) — 이름을 누르면 아래에 뜻·장면이 열린다. 사전은 고정 내용이라 한 번만 받는다.
  const [selected, setSelected] = useState<{ name: string; position: string; basis: string } | null>(null);
  const [glossary, setGlossary] = useState<Record<string, SinsalGlossaryEntry> | null>(null);
  useEffect(() => {
    let alive = true;
    fetchSinsalGlossary()
      .then((g) => { if (alive) setGlossary(g); })
      .catch(() => { if (alive) setGlossary({}); });
    return () => { alive = false; };
  }, []);
  // 결과가 바뀌면(시간 옵션 변경 등) 고른 신살이 사라졌을 수 있어 선택을 푼다.
  useEffect(() => { setSelected(null); }, [result]);
  return (
    <section>
      {/* 사주 원국과 동일하게 외곽 박스 없이 제목 + 자리별 컬럼. */}
      <h2 className="mb-2 flex items-center text-sm font-semibold">
        신살/길성
        <InfoTooltip text="예부터 전해지는 상징적 별칭(길·흉의 신호)입니다. 해석을 풍부하게 하는 보조 정보로 참고하며, 길흉을 단정하지는 않습니다." />
      </h2>
      <div className="flex gap-2">
        {cols.map(([pos, ko]) => {
          const items = sinsal.filter((s) => s.position === pos);
          if (pos === "hour" && isHourUnknown(result)) {
            // 시주 미상 — '해당 없음(-)'과 구분되는 '산출 불가' 자리. 흐린 예시 위에 레이어를 덮는다.
            return (
              <GhostOverlay key={pos} className="flex-1" label="산출 불가" sub="시주 미상">
                <div className="flex h-full flex-col rounded-lg border bg-white p-2">
                  <div className="mb-1 text-center text-xs font-semibold text-gray-500">{ko}</div>
                  <div className="flex flex-1 flex-wrap content-start justify-center gap-1">
                    {["역마살", "천을귀인"].map((n) => (
                      <span key={n} className="rounded border px-1.5 py-0.5 text-[11px]">{n}</span>
                    ))}
                  </div>
                </div>
              </GhostOverlay>
            );
          }
          return (
            <div key={pos} className="flex flex-1 flex-col rounded-lg border bg-white p-2">
              <div className="mb-1 text-center text-xs font-semibold text-gray-500">{ko}</div>
              <div className="flex flex-1 flex-wrap content-start justify-center gap-1">
                {items.length === 0 && <span className="text-[11px] text-gray-300">-</span>}
                {items.map((s, i) => {
                  const on = selected?.name === s.name && selected.position === pos;
                  return (
                    <button
                      type="button"
                      key={i}
                      title={s.basis}
                      aria-pressed={on}
                      onClick={() => setSelected(on ? null : { name: s.name, position: pos, basis: s.basis })}
                      className={`rounded border px-1.5 py-0.5 text-[11px] ${on ? "border-gray-800 bg-gray-800 text-white" : "hover:bg-gray-50"}`}
                    >
                      {s.name}
                    </button>
                  );
                })}
              </div>
            </div>
          );
        })}
      </div>
      {sinsal.length > 0 && !selected && (
        <p className="mt-1.5 text-[11px] text-gray-400">이름을 누르면 풀이가 열려요.</p>
      )}
      {selected && <SinsalDetail picked={selected} entry={glossary?.[selected.name] ?? null} loaded={glossary !== null} />}
    </section>
  );
}

/** 신살 한 개의 풀이 카드 — 뜻·나타나는 모습·양면 + 저작된 항목은 장면·원리·대하는 법·한마디. */
function SinsalDetail({
  picked,
  entry,
  loaded,
}: {
  picked: { name: string; position: string; basis: string };
  entry: SinsalGlossaryEntry | null;
  loaded: boolean;
}) {
  return (
    <div className="mt-2 rounded-lg border border-gray-300 bg-white p-3 text-xs leading-relaxed text-gray-700" role="region" aria-label={`${picked.name} 풀이`}>
      <div className="mb-1 flex flex-wrap items-baseline gap-x-2">
        <b className="text-sm text-gray-900">{picked.name}</b>
        <span className="text-[11px] text-gray-400">{picked.basis}</span>
      </div>
      {!entry ? (
        <p className="text-gray-500">{loaded ? "이 신살은 풀이 문구를 준비하고 있어요." : "풀이를 불러오는 중…"}</p>
      ) : (
        <div className="space-y-1.5">
          <p>{entry.meaning}</p>
          {entry.scenes.length > 0 && (
            <div>
              <div className="font-semibold text-gray-800">이런 모습으로 나타나기 쉬워요</div>
              <ul className="ml-4 list-disc space-y-0.5">
                {entry.scenes.map((sc) => <li key={sc}>{sc}</li>)}
              </ul>
            </div>
          )}
          {entry.scenes.length === 0 && <p>{entry.manifestation}</p>}
          {entry.mechanism && <p><span className="font-semibold text-gray-800">왜 그런가요 · </span>{entry.mechanism}</p>}
          <p><span className="font-semibold text-gray-800">함께 볼 면 · </span>{entry.flip_side}</p>
          {entry.how_to_treat && <p><span className="font-semibold text-gray-800">곁에서는 이렇게 · </span>{entry.how_to_treat}</p>}
          {entry.tease && <p className="rounded bg-amber-50 px-2 py-1 text-amber-900">한마디 · {entry.tease}</p>}
          <p className="text-[11px] text-gray-400">신살은 풀이의 색을 더하는 보조 정보예요. 이것만으로 길흉을 정하지 않아요.</p>
        </div>
      )}
    </div>
  );
}

const LUCK_LABEL_SHORT: Record<string, { txt: string; cls: string }> = {
  pure_yongsin_luck: { txt: "용신운", cls: "bg-emerald-100 text-emerald-800" },
  pure_gisin_luck: { txt: "기신운", cls: "bg-rose-100 text-rose-800" },
  mixed_yongsin_surface: { txt: "천용·지기", cls: "bg-amber-100 text-amber-800" },
  mixed_gisin_surface: { txt: "천기·지용", cls: "bg-amber-100 text-amber-800" },
  partial_yongsin: { txt: "용신(부분)", cls: "bg-emerald-50 text-emerald-700" },
  partial_gisin: { txt: "기신(부분)", cls: "bg-rose-50 text-rose-700" },
  trigger_luck: { txt: "변동", cls: "bg-violet-100 text-violet-800" },
  neutral_luck: { txt: "평운", cls: "bg-gray-100 text-gray-500" },
};

function luckChip(code?: string, fallback?: string) {
  const m = code ? LUCK_LABEL_SHORT[code] : undefined;
  if (!m) return <span className="text-gray-500">{fallback ?? "-"}</span>;
  return <span className={`rounded px-1 py-0.5 text-[10px] ${m.cls}`}>{m.txt}</span>;
}

function polSign(p?: { element: string; score: number } | null) {
  if (!p) return "";
  const s = p.score > 0.15 ? "↑" : p.score < -0.15 ? "↓" : "·";
  return `${p.element}${s}`;
}

// 만세력 카드 한 칸: 상단 라벨 + 천간/십성 박스 + 지지/운성 박스(오행색). 선택·클릭 지원.
// 삼재 배지 색 — 복(emerald)/평(violet)/악(rose)/미평가(violet). 색은 '성격'이지 길흉 확정이 아니다.
const SAMJAE_QUALITY_STYLE: Record<string, string> = {
  bok: "bg-emerald-50 text-emerald-700 ring-emerald-200",
  normal: "bg-violet-50 text-violet-700 ring-violet-200",
  ak: "bg-rose-50 text-rose-700 ring-rose-200",
  none: "bg-violet-50 text-violet-700 ring-violet-200",
};

function samjaeTitle(s: SamjaeInfo): string {
  const head = `${s.label_ko} — ${s.theme_ko}`;
  const quality = s.quality_label
    ? `\n${s.quality_label} 성격 우세(강도 ${s.strength_label ?? "-"})${s.overlap_label ? ` · ${s.overlap_label}` : ""}` +
      (s.stage_quality_phrase ? `\n단계×성격: ${s.stage_quality_phrase}` : "")
    : "";
  const evidence = s.evidence && s.evidence.length > 0
    ? `\n근거: ${s.evidence.map((e) => `${e.note}(${e.effect === "positive" ? "+" : e.effect === "negative" ? "−" : "·"})`).join(" / ")}`
    : "";
  return `${head}${quality}${evidence}\n${s.basis} · 입춘 기준 세운 · 복=대길 아님, 악=사고 확정 아님(작용 조건의 우세 방향)`;
}

// 민속 흉방 배지 제목 — '민속에서는 ○쪽은 …라는 이유로 피하는 방향' 추가 정보(개인 12신살·삼재와 별개).
function folkTitle(hits: FolkTabooHit[]): string {
  // 범위는 엔진이 만든 8·24방위 문구(range_ko)를 그대로 쓴다 — 4방 한 글자만으로는 걸치는 칸이 안 보인다.
  const lines = hits.map((h) =>
    `${h.direction8 ?? h.direction}쪽 — ${h.name_ko}${h.range_ko ? `(${h.range_ko})` : ""}: 민속에서는 ${h.reason_ko}는 이유로 피하는 방향으로 봅니다.`,
  );
  return `민속 흉방(${hits[0]?.basis_ko ?? ""}) — 이사·개업·증축·터파기 등 큰 공간 변동에 한함\n${lines.join("\n")}\n개인 12신살 방향·삼재와 별개 층 · 흉사 확정 아님`;
}

function LuckCol({
  topLabel, stem, branch, stemEl, branchEl, stemGod, branchGod, unseong, sinsal, samjae, folk,
  current, selected, onClick, colRef,
}: {
  topLabel: string;
  stem: string;
  branch: string;
  stemEl?: string;
  branchEl?: string;
  stemGod: string;
  branchGod: string;
  unseong?: string;
  sinsal?: LuckSinsal[];
  samjae?: SamjaeInfo | null;
  folk?: FolkTabooHit[];
  current?: boolean;
  selected?: boolean;
  onClick?: () => void;
  colRef?: React.Ref<HTMLButtonElement>;
}) {
  const ring = selected
    ? "ring-2 ring-indigo-400 bg-indigo-50"
    : current
      ? "ring-1 ring-yellow-300 bg-yellow-50"
      : "";
  return (
    <button ref={colRef} type="button" onClick={onClick}
      className={`flex w-16 shrink-0 flex-col items-center gap-1 rounded p-1.5 ${ring} ${onClick ? "cursor-pointer hover:bg-gray-50" : ""}`}>
      <div className="text-[11px] font-semibold leading-none text-gray-700">{topLabel}</div>
      <div className="text-[10px] leading-none text-gray-400">{stemGod}</div>
      <div className="w-full">
        <div className={`rounded-t border text-center ${elementStyle(stemEl)}`}>
          <div className="pt-1.5 text-lg font-bold leading-none">{stem}</div>
          <div className="pb-1 pt-0.5 text-[10px] leading-none opacity-80">{ganjiKo(stem)}</div>
        </div>
        <div className={`rounded-b border-x border-b text-center ${elementStyle(branchEl)}`}>
          <div className="pt-1.5 text-lg font-bold leading-none">{branch}</div>
          <div className="pb-1 pt-0.5 text-[10px] leading-none opacity-80">{ganjiKo(branch)}</div>
        </div>
      </div>
      <div className="text-[10px] leading-none text-gray-400">{branchGod}</div>
      {unseong && <div className="text-[10px] leading-none text-gray-400">{unseong}</div>}
      {samjae && (
        <span
          title={samjaeTitle(samjae)}
          className={`rounded px-1 text-[9px] font-medium leading-tight ring-1 ${SAMJAE_QUALITY_STYLE[samjae.quality ?? "none"]}`}
        >
          {samjae.label_ko}{samjae.quality_label ? `·${samjae.quality_label.charAt(0)}` : ""}
        </span>
      )}
      {folk && folk.length > 0 && (
        <span
          title={folkTitle(folk)}
          className="rounded bg-stone-100 px-1 text-[9px] font-medium leading-tight text-stone-600 ring-1 ring-stone-200"
        >
          흉방 {Array.from(new Set(folk.map((h) => h.direction))).join("·")}
        </span>
      )}
      {sinsal && visibleSinsal(sinsal).length > 0 && (
        <div className="mt-0.5 w-full border-t border-gray-200 pt-0.5">
          <div className="flex flex-wrap justify-center gap-x-0.5 gap-y-px leading-tight">
            {visibleSinsal(sinsal).map((s, i) => (
              <span
                key={i}
                className={s.name === "복음"
                  ? "text-[9px] font-medium text-amber-600"
                  : "text-[9px] text-gray-500"}
              >
                {s.name}
              </span>
            ))}
          </div>
        </div>
      )}
    </button>
  );
}

// 선택한 세운의 삼재·민속 흉방 상세 — 월운 스트립 하단에 연도와 함께 노출(2026-09-22 데굴님 지시).
// 배지의 title 툴팁은 마우스 오버 전용이라 모바일에서 볼 수 없었다. 세운 컬럼을 탭(=선택)하는 기존
// 제스처로 같은 정보를 펼친다. 배지가 없는 해는 렌더하지 않는다(무소음).
// 구조 배합 흐름 종합 — 대운·세운·월운에 나눠 보이던 '구조 변화'를 한 영역으로 합쳤다(2026-10-17 데굴님 제안).
// 셀의 '구조 N' 배지는 2026-10-19 제거(데굴님 지적): 숫자가 상한 3줄 기준이라 전체 변화 수가 아니었고,
// title 툴팁은 모바일에서 볼 수 없었다. 신살 글자의 마우스 오버 설명도 같은 이유로 함께 제거.
// 구조 변화는 이 영역(접이식)에서만 읽는다. API 의 pattern_changes 필드는 계약 유지(화면 미표시).
const CELL_SYMBOL: Record<PatternTimelineCell["status"], string> = {
  new: "＋", strengthened: "↑", weakened: "↓", resolved: "×", unchanged: "·",
};
const CELL_CLASS: Record<PatternTimelineCell["status"], string> = {
  new: "text-emerald-700 font-semibold", strengthened: "text-sky-700", weakened: "text-amber-700",
  resolved: "text-rose-700 font-semibold", unchanged: "text-gray-300",
};
function cellSymbol(c: PatternTimelineCell | null): string {
  if (!c) return "·";
  if (c.status === "unchanged") return c.operating ? "●" : "·";
  return CELL_SYMBOL[c.status];
}
function cellClass(c: PatternTimelineCell | null): string {
  if (!c) return "text-gray-300";
  if (c.status === "unchanged") return c.operating ? "text-gray-500" : "text-gray-300";
  return CELL_CLASS[c.status];
}
function PatternTimelinePanel({ tl, loading }: { tl: PatternTimeline | null; loading: boolean }) {
  if (!tl) {
    return loading ? <p className="mt-2 text-[11px] text-gray-400">구조 배합 흐름 불러오는 중…</p> : null;
  }
  if (tl.hour_unknown) {
    return (
      <GhostOverlay className="mt-2" label="산출 불가" sub="시주 미상 — 세력 기반 구조 흐름은 후보 시진에 따라 달라집니다">
        <div className="rounded-md border border-gray-200 bg-white px-2.5 py-2 text-[11px] text-gray-500">
          재다신약(財多身弱) 원국 성립 → 대운 완화 → 세운 해소 → 3·4월 재활성
        </div>
      </GhostOverlay>
    );
  }
  const stemPairRows = tl.stem_pair_rows ?? [];
  if (tl.rows.length === 0 && stemPairRows.length === 0) return null;
  // 배치(2026-12-30 데굴님 지적 — "구조 캘린더와 구조 설명이 떨어져 있어 혼란"): 표마다 한 묶음으로 두고
  // 묶음 안에서 기호 → 표 → 그 표의 설명 → 읽는 법 순으로 싣는다. 구조 배합의 설명이 글자 물상 표 아래에
  // 떨어져 있던 것을 제 표 바로 아래로 옮겼고, 글자 물상은 마우스 오버로만 보이던 뜻을 표 아래에 적는다.
  return (
    <Collapsible title={`${tl.year}년 구조 배합 흐름 (원국 → 대운 → 세운 → 월)`} className="mt-2">
      <p className="text-[10px] leading-snug text-gray-500">
        각 칸은 직전 층 대비(대운=원국, 세운=대운, 월=세운)입니다.
      </p>
      {tl.rows.length > 0 && (
        <TimelineSection title="구조 배합" className="mt-2">
          <TimelineLegend items={PATTERN_LEGEND} />
          <TimelineTable
            tl={tl} head="배합" natalLabel="성립"
            rows={tl.rows.map((r) => ({ ...r, key: r.pattern_id }))}
          />
          <div className="mt-3 text-[10px] font-medium text-gray-500">구조별 흐름</div>
          <ul className="mt-1 divide-y divide-gray-100 border-y border-gray-100 text-[11px] text-gray-700">
            {tl.rows.map((r) => {
              const flags = r.flags.map((f) => FLAG_KO[f]).filter(Boolean);
              return (
                <li key={r.pattern_id} className="py-1.5 sm:flex sm:gap-3">
                  <div className="shrink-0 font-semibold text-gray-800 sm:w-20">{r.name_ko}</div>
                  <div className="min-w-0">
                    <FlowSteps summary={r.summary} />
                    {flags.length > 0 && (
                      <div className="mt-0.5 text-[10px] leading-snug text-gray-500">{flags.join(" · ")}</div>
                    )}
                    {legLines(r, tl.month_labels).map((ln) => (
                      <div key={ln} className="mt-0.5 text-[10px] leading-snug text-gray-500">근거 글자 — {ln}</div>
                    ))}
                  </div>
                </li>
              );
            })}
          </ul>
          <p className="mt-2 text-[10px] leading-snug text-gray-400">
            대운 칸은 그 10년 동안 원국처럼 깔리는 판의 변화이고, 세운·월 칸은 그 해·그 달에만 나타나는 작동입니다 — 세운·월 칸의 ＋는 그 기간에 조건이 갖춰지는 &lsquo;발동&rsquo;, ×는 그 해에 막히는 &lsquo;차단&rsquo;입니다(원국 구조가 바뀌는 것은 아닙니다).
            구조 작동의 변화이지 길흉 판정이 아닙니다.
          </p>
        </TimelineSection>
      )}
      {/* 글자 물상(2026-12-29) — 일간이 운 천간과 만나 서는 그림과 원국 칸의 묶임.
          구조 배합과 같은 층 비교(대운=원국, 세운=대운, 월=세운)지만 세력이 아니라 글자가 만난 모양이라 묶음을 따로 둔다. */}
      {stemPairRows.length > 0 && (
        <TimelineSection title="글자 물상(일간 기준)" className="mt-3">
          <TimelineLegend items={STEM_PAIR_LEGEND} />
          <TimelineTable
            tl={tl} head="물상" natalLabel="있음"
            rows={stemPairRows.map((r) => ({ ...r, key: r.other, title: r.text }))}
          />
          <div className="mt-3 text-[10px] font-medium text-gray-500">물상의 뜻</div>
          <ul className="mt-1 divide-y divide-gray-100 border-y border-gray-100 text-[11px] text-gray-700">
            {stemPairRows.map((r) => (
              <li key={r.other} className="py-1.5 sm:flex sm:gap-3">
                <div className="shrink-0 font-semibold text-gray-800 sm:w-20">{r.name_ko}</div>
                <div className="min-w-0 leading-snug">{r.text}</div>
              </li>
            ))}
          </ul>
          <p className="mt-2 text-[10px] leading-snug text-gray-400">
            대운 칸은 그 10년 동안 원국 글자처럼 함께 서는 그림, 세운·월 칸은 그 해·그 달에만 스치는 그림입니다.
            두 글자가 만난 모양의 이름이지 길흉 판정이 아닙니다.
          </p>
        </TimelineSection>
      )}
    </Collapsible>
  );
}
// 표의 기호 범례 — 칸과 같은 색으로 보여 표와 이어 읽게 한다.
const PATTERN_LEGEND: Array<[string, string, string]> = [
  ["＋", "신규 성립", CELL_CLASS.new], ["↑", "강화", CELL_CLASS.strengthened], ["↓", "완화", CELL_CLASS.weakened],
  ["×", "해소", CELL_CLASS.resolved], ["●", "작동 중", "text-gray-500"], ["·", "변동 없음", "text-gray-400"],
];
const STEM_PAIR_LEGEND: Array<[string, string, string]> = [
  ["＋", "듦", CELL_CLASS.new], ["↑", "겹쳐 듦", CELL_CLASS.strengthened], ["↓", "약해짐", CELL_CLASS.weakened],
  ["×", "멈춤", CELL_CLASS.resolved], ["●", "서 있음", "text-gray-500"],
];
function TimelineLegend({ items }: { items: Array<[string, string, string]> }) {
  return (
    <div className="flex flex-wrap gap-x-3 gap-y-1 text-[10px] text-gray-500">
      {items.map(([sym, label, cls]) => (
        <span key={label} className="inline-flex items-center gap-1">
          <span className={`inline-block w-3 text-center text-[11px] ${cls}`}>{sym}</span>
          {label}
        </span>
      ))}
    </div>
  );
}
/** 표 하나와 그 설명을 한데 묶는 흰 바탕 묶음 — 펼친 카드의 회색 바탕 위에서 경계가 보이게 한다. */
function TimelineSection({ title, className = "", children }: { title: string; className?: string; children: ReactNode }) {
  return (
    <section className={`rounded-md border border-gray-200 bg-white ${className}`}>
      <h4 className="border-b border-gray-100 px-2.5 py-2 text-xs font-semibold text-gray-800">{title}</h4>
      <div className="px-2.5 py-2.5">{children}</div>
    </section>
  );
}
interface TimelineTableRow {
  key: string;
  name_ko: string;
  name_hanja: string;
  natal_established: boolean;
  daewoon: PatternTimelineCell | null;
  year: PatternTimelineCell | null;
  months: Array<PatternTimelineCell | null>;
  title?: string;
}
/** 원국 → 대운 → 세운 → 월 표(구조 배합·글자 물상 공용). 이름 칸은 좁은 화면에서 옆으로 밀어도 남게 고정한다. */
function TimelineTable({ tl, head, natalLabel, rows }: {
  tl: PatternTimeline; head: string; natalLabel: string; rows: TimelineTableRow[];
}) {
  return (
    <div className="mt-2 overflow-x-auto">
      <table className="w-full text-center text-[11px]">
        <thead className="text-gray-500">
          <tr className="border-b border-gray-200">
            <th className="sticky left-0 bg-white px-1 py-1.5 text-left font-medium">{head}</th>
            <th className="whitespace-nowrap px-1 py-1.5 font-medium">원국</th>
            <th className="whitespace-nowrap px-1 py-1.5 font-medium">대운{tl.daewoon_ganji ? ` ${tl.daewoon_ganji}` : ""}</th>
            <th className="whitespace-nowrap border-r-2 border-gray-300 px-1 py-1.5 font-medium">세운{tl.year_ganji ? ` ${tl.year_ganji}` : ""}</th>
            {/* 월 순서는 간지 스트립과 같게 우→좌 오름차순(12월이 왼쪽) — 2026-10-17 데굴님 지적.
                칸마다 왼쪽 구분선을 두어 월 경계를 보이게 한다. */}
            {[...tl.month_labels].map((m, i) => ({ m, i })).reverse().map(({ m, i }) => (
              <th key={m} className="border-l border-gray-200 px-1 py-1.5 font-normal" title={`${m} ${tl.month_ganji[i] ?? ""}`}>
                {Number(m.slice(5))}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-gray-100">
          {rows.map((r) => (
            <tr key={r.key}>
              <td className="sticky left-0 whitespace-nowrap bg-white px-1 py-1.5 text-left text-gray-700" title={r.title}>
                {r.name_ko}{r.name_hanja ? <span className="ml-0.5 text-[10px] text-gray-400">{r.name_hanja}</span> : null}
              </td>
              <td className="whitespace-nowrap px-1 py-1.5">{r.natal_established ? <span className="text-gray-700">{natalLabel}</span> : <span className="text-gray-300">–</span>}</td>
              <td className={`whitespace-nowrap px-1 py-1.5 ${cellClass(r.daewoon)}`}>{r.daewoon && r.daewoon.status !== "unchanged" ? r.daewoon.label : cellSymbol(r.daewoon)}</td>
              <td className={`whitespace-nowrap border-r-2 border-gray-300 px-1 py-1.5 ${cellClass(r.year)}`}>{r.year && r.year.status !== "unchanged" ? r.year.label : cellSymbol(r.year)}</td>
              {r.months.map((c, i) => ({ c, i })).reverse().map(({ c, i }) => (
                <td key={i} className={`border-l border-gray-200 px-1 py-1.5 ${cellClass(c)}`} title={c ? `${tl.month_labels[i]} ${c.label}${c.legs ? ` — ${c.legs}` : ""}` : tl.month_labels[i]}>
                  {cellSymbol(c)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
/** 엔진이 만든 흐름 한 줄("원국 성립 → 대운 해소 → 4·5월 강화")을 단계마다 끊어 보이게 한다(문구는 그대로). */
function FlowSteps({ summary }: { summary: string }) {
  const steps = summary.split(" → ");
  return (
    <div className="flex flex-wrap items-center gap-x-1 gap-y-0.5 leading-snug">
      {steps.map((s, i) => (
        <span key={i} className="inline-flex items-center gap-1">
          {i > 0 && <span aria-hidden="true" className="text-gray-300">→</span>}
          <span className={i === 0 ? "text-gray-500" : "text-gray-800"}>{s}</span>
        </span>
      ))}
    </div>
  );
}
/** 신규 성립 칸의 다리별 근거 글자(엔진 값) — 어느 글자가 어느 십성으로 구조를 세웠는지. */
function legLines(r: PatternTimelineRow, monthLabels: string[]): string[] {
  const out: string[] = [];
  if (r.daewoon?.legs) out.push(`대운: ${r.daewoon.legs}`);
  if (r.year?.legs) out.push(`세운: ${r.year.legs}`);
  r.months.forEach((c, i) => {
    if (c?.legs) out.push(`${Number((monthLabels[i] ?? "").slice(5, 7)) || i + 1}월: ${c.legs}`);
  });
  return out;
}
const FLAG_KO: Record<string, string> = {
  burden: "일간이 약한데 식상·재성이 커서 부담으로도 작동",
  over_control: "제어가 지나쳐 눌리는 쪽의 쓸모까지 막힐 수 있음",
  competition: "다른 구조와 함께 작동(경쟁)",
  broken: "한쪽 글자가 합거·충으로 손상",
  reversal: "해소를 넘어 일간 쪽이 과해져 반대 불균형으로 넘어갈 수 있음",
  no_yin: "인성이 없는 무인(無印) 구조",
  wealth_feeds_killing: "재성이 칠살을 생해 제살 효과가 상쇄될 수 있음",
  dm_lacks_support: "일간이 통근·비겁·인성 어디에도 의지할 곳이 없음",
  yin_restrains_output: "인성이 식상을 눌러 과한 제살이 완화됨",
  rescued: "인성 또는 재성이 끼어 충돌이 완화됨",
  mixed_officer: "정관·편관이 함께 있는 관살혼잡(강한 쪽 이름으로 표시)",
  via_transform: "합화(合化)로 바뀐 세력이 포함됨",
  weak_dm: "일간이 약해 감당이 부족(비겁·인성 운에서 쓸 힘이 생김)",
  supported: "비겁·인성이 일간을 받쳐 감당할 힘이 생김",
  strong_dm_seal: "일간과 인성이 이미 강해, 살의 힘이 인성을 거쳐 일간을 더 키우는 쪽으로 쏠릴 수 있음",
};

function SelectedYearNote({ pillar, bare = false }: { pillar: LuckPillar; bare?: boolean }) {
  const samjae = pillar.samjae ?? null;
  const folk = pillar.folk_taboos ?? [];
  // 참고층(태세·세파) — 배지에는 없고 이 상세에만 싣는다(2026-11-24 데굴님 승인, docs/19 §5-6).
  const ground = pillar.folk_ground_taboos ?? [];
  if (!samjae && folk.length === 0) return null;
  return (
    <div className={bare
      ? "text-[11px] leading-snug text-gray-700"
      : "mt-1 rounded-md border border-gray-200 bg-gray-50 px-2.5 py-2 text-[11px] leading-snug text-gray-700"}>
      <div className="mb-1 font-semibold text-gray-800">
        {pillar.label}년 {pillar.stem}{pillar.branch}({ganjiKo(pillar.stem)}{ganjiKo(pillar.branch)})
        {!bare && <span className="ml-1 font-normal text-[10px] text-gray-400">선택한 해 상세 정보</span>}
      </div>
      {samjae && (
        <div className="mb-1.5">
          <span className={`mr-1 rounded px-1 text-[10px] font-medium ring-1 ${SAMJAE_QUALITY_STYLE[samjae.quality ?? "none"]}`}>
            {samjae.label_ko}{samjae.quality_label ? `·${samjae.quality_label}` : ""}
          </span>
          <span>{samjae.theme_ko}</span>
          {samjae.quality_label && (
            <div className="mt-0.5 text-gray-600">
              {samjae.quality_label} 성격 우세(강도 {samjae.strength_label ?? "-"})
              {samjae.overlap_label ? ` · ${samjae.overlap_label}` : ""}
              {samjae.stage_quality_phrase ? ` · ${samjae.stage_quality_phrase}` : ""}
            </div>
          )}
          {samjae.evidence && samjae.evidence.length > 0 && (
            <div className="mt-0.5 text-gray-500">
              근거: {samjae.evidence.map((e) => `${e.note}(${e.effect === "positive" ? "+" : e.effect === "negative" ? "−" : "·"})`).join(" / ")}
            </div>
          )}
          <div className="mt-0.5 text-[10px] text-gray-400">
            {samjae.basis} · 입춘 기준 세운 · 복=대길 아님, 악=사고 확정 아님(작용 조건의 우세 방향)
          </div>
        </div>
      )}
      {folk.length > 0 && (
        <div>
          <div className="mb-0.5">
            <span className="mr-1 rounded bg-stone-100 px-1 text-[10px] font-medium text-stone-600 ring-1 ring-stone-200">
              민속 흉방
            </span>
            <span className="text-gray-500">{folk[0]?.basis_ko} · 이사·개업·증축·터파기 등 큰 공간 변동에 한함</span>
          </div>
          <div className="flex flex-wrap items-start gap-x-4 gap-y-2">
            <div className="min-w-0 flex-1 basis-64">
              <ul className="ml-3 list-disc space-y-1">
                {folk.map((h) => (
                  <li key={h.key}>
                    <span className="font-medium">{h.direction8 ?? h.direction}쪽 {h.name_ko}</span>
                    {h.span_ko ? `(${h.span_ko} 고정)` : ""}
                    {" — "}민속에서는 {h.reason_ko}는 이유로 피하는 방향으로 봅니다.
                    {h.mitigation_ko ? ` 다만 ${h.mitigation_ko}` : ""}
                    {h.range_ko && (
                      <div className="text-gray-600">
                        <span className="font-medium text-gray-700">범위</span> {h.range_ko}
                        <span className="text-gray-400"> · {folkDegreeLabel(h)}</span>
                      </div>
                    )}
                  </li>
                ))}
              </ul>
              {ground.length > 0 && (
                <div className="mt-1.5">
                  <div className="text-gray-500">
                    <span className="mr-1 rounded border border-dashed border-stone-400 px-1 text-[10px] font-medium text-stone-600">
                      참고
                    </span>
                    동토·좌향 참고 자리 — 이사 판정에는 넣지 않고 건축·터파기·집 좌향에서만 꺼립니다.
                  </div>
                  <ul className="ml-3 mt-0.5 list-disc space-y-0.5 text-gray-600">
                    {ground.map((h) => (
                      <li key={h.key}>
                        <span className="font-medium text-gray-700">{h.name_ko}</span> {h.range_ko}
                        <span className="text-gray-400"> · {folkDegreeLabel(h)}</span>
                        {h.mitigation_ko ? ` — ${h.mitigation_ko}` : ""}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
            {folk.some((h) => (h.mountains ?? []).length > 0) && <FolkCompass move={folk} ground={ground} />}
          </div>
          <div className="mt-1 text-[10px] text-gray-400">
            24방위는 한 칸 15°이고 8방위 한 칸(45°)은 세 칸입니다 — 같은 북서쪽이라도 표시된 칸만 해당합니다.
            각도는 현재 집을 기준점으로 정북 0°에서 시계 방향입니다.
          </div>
          <div className="mt-0.5 text-[10px] text-gray-400">
            개인 12신살 방향·삼재와 별개 층 · 흉사 확정 아님 · 바라보기·머리·위치·출입구 배치에는 적용하지 않음
          </div>
        </div>
      )}
    </div>
  );
}

function LuckStrip({
  label,
  hint,
  note,
  children,
}: {
  label: string;
  hint?: string;
  note?: ReactNode;
  children: ReactNode;
}) {
  return (
    <div className="mt-4">
      <p className="mb-1.5 text-xs font-semibold text-gray-700">
        {label}
        {hint && <span className="ml-1 font-normal text-[10px] text-gray-400">{hint}</span>}
      </p>
      {/* note: 서브타이틀 아래·컬럼 위에 들어가는 보조 설명(예: 대운의 순행/대운수). */}
      {note}
      {/* 우→좌 오름차순(작은 값이 오른쪽): 렌더 시 배열을 역순으로 넘긴다.
          py로 선택 링이 스크롤 컨테이너에 잘리지 않도록 여백 확보.
          md↑(카드 폭 충분)에서는 gap을 좁혀 10칸이 가로 스크롤 없이 들어가게 한다. */}
      <div className="flex gap-2 overflow-x-auto px-1 pt-1.5 pb-2 md:gap-1">{children}</div>
    </div>
  );
}

// 선택/현재 칸을 가로 스크롤 컨테이너의 가운데로(페이지 세로 스크롤은 건드리지 않음).
function centerInScroll(el: HTMLElement | null) {
  const p = el?.parentElement;
  if (!el || !p) return;
  p.scrollLeft = el.offsetLeft - p.clientWidth / 2 + el.offsetWidth / 2;
}

export function LuckPanel({
  result,
  profile,
  timeOptions,
  calibration,
}: {
  result: ManseResult;
  profile?: Profile;
  calibration?: CalibrationResult | null;
  // 화면에 표시 중인 차트와 같은 시간옵션(균시차 토글 상태)으로 월운을 계산하기 위한 전달값.
  timeOptions?: Record<string, unknown>;
}) {
  const lc = useMemo(
    () => applyCalibrationToLuckCycles(result.luck_cycles, calibration ?? null),
    [result.luck_cycles, calibration],
  );
  const router = useRouter();
  const [selDaewoon, setSelDaewoon] = useState<number>(lc?.current_daewoon_index ?? 0);
  const [selYear, setSelYear] = useState<number | null>(lc?.current_year ?? null);
  const [monthsCache, setMonthsCache] = useState<Record<number, LuckPillar[]>>(
    lc?.current_year != null ? { [lc.current_year]: lc.monthly_luck } : {},
  );
  const [loadingYear, setLoadingYear] = useState<number | null>(null);
  // 구조 배합 흐름(원국→대운→세운→월) — 선택 연도 단위로 조회·캐시.
  const [timelineCache, setTimelineCache] = useState<Record<number, PatternTimeline>>({});
  const [loadingTimeline, setLoadingTimeline] = useState<number | null>(null);
  const dwRef = useRef<HTMLButtonElement>(null);
  const syRef = useRef<HTMLButtonElement>(null);
  const moRef = useRef<HTMLButtonElement>(null);
  // 최초/선택 변경 시 선택 칸을 가운데로 스크롤.
  useEffect(() => centerInScroll(dwRef.current), []);
  useEffect(() => centerInScroll(syRef.current), [selDaewoon]);
  useEffect(() => centerInScroll(moRef.current), [selYear, monthsCache]);
  // 균시차 토글 등으로 결과가 재계산되면 이전 옵션 기준의 월운 캐시를 버리고 재시드.
  // 흐름표 캐시 세대 — 결과(lc)가 바뀌면 올려서, 그 전에 시작한 조회 결과는 버린다.
  const tlEpoch = useRef(0);
  useEffect(() => {
    setMonthsCache(lc?.current_year != null ? { [lc.current_year]: lc.monthly_luck } : {});
    tlEpoch.current += 1;
    setTimelineCache({});
  }, [lc]);
  // 선택 연도의 구조 배합 흐름 조회(캐시 미적중 시).
  // 2026-10-17 새로고침 누락 수정: ①캐시가 비워지면(위 효과) 다시 조회되도록 의존성에 캐시를 둔다
  // ②timeOptions 객체 식별자가 렌더마다 바뀌어도 진행 중인 조회를 취소하지 않는다(세대 번호로만 걸러냄)
  // ③동시 중복 조회는 진행 중인 연도 집합으로 막는다.
  // 2026-11-28 첫 진입 간헐 누락 수정: ④조회 도중 결과가 한 번 더 바뀌면(저장된 검증 결과 도착 등)
  // 세대가 올라가 그 조회 결과는 버려지는데, 그 순간에는 ③ 때문에 새 조회도 시작되지 못했다. 조회가
  // 끝난 뒤에는 의존성이 바뀌지 않아 다시 시도할 계기가 없었다 → 버려진 조회가 끝나면 재시도 표지를
  // 올려 현재 세대로 다시 조회한다.
  const tlInflight = useRef<Set<number>>(new Set());
  const [tlRetry, setTlRetry] = useState(0);
  const timeOptionsKey = JSON.stringify(timeOptions ?? {});
  useEffect(() => {
    if (selYear == null || !profile || timelineCache[selYear] || tlInflight.current.has(selYear)) return;
    const year = selYear;
    const epoch = tlEpoch.current;
    tlInflight.current.add(year);
    setLoadingTimeline(year);
    fetchPatternTimeline(profile, year, undefined, timeOptions)
      .then((tl) => {
        if (tlEpoch.current === epoch) setTimelineCache((c) => (c[year] ? c : { ...c, [year]: tl }));
      })
      .catch(() => { /* 무시: 실패 시 영역 미표시 */ })
      .finally(() => {
        tlInflight.current.delete(year);
        if (tlEpoch.current !== epoch) {
          // 이 조회는 옛 세대 것이라 버려졌다 — 로딩 표시는 그대로 두고 현재 세대로 다시 조회한다.
          setTlRetry((n) => n + 1);
          return;
        }
        setLoadingTimeline((cur) => (cur === year ? null : cur));
      });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selYear, profile, timeOptionsKey, timelineCache, tlRetry]);
  if (!lc) return null;

  const jiao = (lc.trace?.exact_jiao_un_dates as string[] | undefined) ?? [];
  const curMonthLabel =
    lc.current_year != null && lc.current_month != null
      ? `${lc.current_year}-${String(lc.current_month).padStart(2, "0")}`
      : null;

  const sewoon = lc.daewoon_table[selDaewoon]?.sewoon ?? [];
  const months = selYear != null ? monthsCache[selYear] ?? [] : [];

  const loadMonths = async (year: number) => {
    if (year === lc.current_year || monthsCache[year] || !profile) return;
    setLoadingYear(year);
    try {
      const m = await fetchLuckMonths(profile, year, undefined, timeOptions);
      const adjusted = applyCalibrationToLuckPillars(m, calibration ?? null);
      setMonthsCache((c) => ({ ...c, [year]: adjusted }));
    } catch {
      /* 무시: 로딩 실패 시 빈 상태 */
    } finally {
      setLoadingYear(null);
    }
  };

  const selectDaewoon = (idx: number) => {
    setSelDaewoon(idx);
    const years = (lc.daewoon_table[idx]?.sewoon ?? []).map((s) => Number(s.label));
    const y = lc.current_year != null && years.includes(lc.current_year) ? lc.current_year : years[0];
    setSelYear(y ?? null);
    if (y != null) loadMonths(y);
  };
  const selectYear = (year: number) => {
    setSelYear(year);
    loadMonths(year);
  };
  const selectMonth = (label: string) => {
    const [yy, mm] = label.split("-");
    router.push(`/calendar/${Number(yy)}/${Number(mm)}`);
  };

  return (
    <Card title="대운 · 세운 · 월운" info="10년·1년·1달 단위로 흘러오는 운의 흐름입니다. 타고난 사주는 그대로 두고, 시기마다 어떤 기운이 더해지는지 봅니다.">
      <LuckStrip
        label="대운"
        hint="선택 시 해당 세운이 표시됩니다"
        note={
          <p className="text-xs text-gray-600">
            {lc.direction === "forward" ? "순행" : "역행"} · 대운수{" "}
            {result.hour_unknown?.daewoon_start_range
              ? `${result.hour_unknown.daewoon_start_range[0]}~${result.hour_unknown.daewoon_start_range[1]}세(시각 범위)`
              : `${lc.start_age}세`}
            {lc.current_age != null && ` · 현재 ${lc.current_age}세`}
          </p>
        }
      >
        {[...lc.daewoon_table].reverse().map((d) => (
          <LuckCol key={d.index} topLabel={`${d.start_age}세`} stem={d.stem} branch={d.branch}
            stemEl={d.stem_effect?.element} branchEl={d.branch_effect?.element}
            stemGod={d.stem_ten_god} branchGod={d.branch_ten_god} unseong={d.twelve_unseong}
            sinsal={d.luck_sinsal}
            current={d.index === lc.current_daewoon_index} selected={d.index === selDaewoon}
            colRef={d.index === selDaewoon ? dwRef : undefined}
            onClick={() => selectDaewoon(d.index)} />
        ))}
      </LuckStrip>
      {/* 대운 상세 정리 — 패널 맨 아래에 있던 것을 대운 스트립 바로 아래로(2026-10-17 데굴님: 종합 정보가
          눈에 들어오게 층 순서대로 배치). */}
      <Collapsible title="대운 상세 정리" className="mt-2">
        <div className="overflow-x-auto">
          <table className="w-full text-center text-[11px]">
            <thead className="text-gray-400">
              <tr className="border-b">
                <th className="px-2 py-1.5">나이</th><th className="px-2 py-1.5">간지</th>
                <th className="px-2 py-1.5">십성</th><th className="px-2 py-1.5">운성</th>
                <th className="px-2 py-1.5">용신관계</th><th className="px-2 py-1.5">교운일</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-100">
              {lc.daewoon_table.map((d) => (
                <tr key={d.index} className={d.index === lc.current_daewoon_index ? "bg-yellow-50 font-semibold" : ""}>
                  <td className="px-2 py-2 align-middle">{d.start_age}</td>
                  <td className="px-2 py-2 align-middle">{d.ganji}</td>
                  <td className="px-2 py-2 align-middle">{d.stem_ten_god}/{d.branch_ten_god}</td>
                  <td className="px-2 py-2 align-middle">{d.twelve_unseong}</td>
                  <td className="px-2 py-2 align-middle" title={d.luck_summary}>
                    <div className="flex justify-center">{luckChip(d.luck_label_code, d.yongsin_relation)}</div>
                    <div className="mt-0.5 text-[9px] text-gray-400">천{polSign(d.stem_effect)} 지{polSign(d.branch_effect)}</div>
                    {/* 보라색 동태 설명: '·' 기준으로 의미 단위를 줄바꿈. 항상 2줄 높이 예약 → 셀 균일 */}
                    <div className="mx-auto mt-0.5 min-h-[2.2em] max-w-[9rem] text-[9px] leading-tight text-violet-500">
                      {(d.branch_effect?.branch_label ?? "")
                        .split("·")
                        .map((p) => p.trim())
                        .filter(Boolean)
                        .map((part) => (
                          <div key={part} className="break-keep">{part}</div>
                        ))}
                    </div>
                  </td>
                  <td className="whitespace-nowrap px-2 py-2 align-middle text-[10px] text-gray-500">{jiao[d.index] ?? "-"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <dl className="mt-2 space-y-1 text-[10px] leading-snug text-gray-500">
          <div>
            <dt className="inline font-semibold text-gray-600">천간 · 지지</dt>
            <dd className="inline"> — 천간=드러나는 기회·표면, 지지=실제 기반·환경 (↑용신 ↓기신)</dd>
          </div>
          <div>
            <dt className="inline font-semibold text-gray-600">혼합운</dt>
            <dd className="inline"> — 천용·지기=겉은 기회·현실 부담, 천기·지용=초반 압박·기반 회복</dd>
          </div>
          <div>
            <dt className="inline font-semibold text-violet-500">지지 동태(보라)</dt>
            <dd className="inline"> — 전실(세운·월운·일운 지지가 공망 글자)=실속·지연(작동력↓, 대운은 미적용), 충=사건화·변동(트리거↑), 전실·충=비었던 글자가 충 자극까지 받아 사건화(불안정)</dd>
          </div>
        </dl>
      </Collapsible>

      {sewoon.length > 0 && (
        <LuckStrip label="세운" hint="선택 시 월운·세운 상세(삼재·흉방)·구조 배합 흐름이 표시됩니다">
          {[...sewoon].reverse().map((y) => (
            <LuckCol key={y.label} topLabel={y.label} stem={y.stem} branch={y.branch}
              stemEl={y.stem_effect?.element} branchEl={y.branch_effect?.element}
              stemGod={y.stem_ten_god} branchGod={y.branch_ten_god} unseong={y.twelve_unseong}
              sinsal={y.luck_sinsal} samjae={y.samjae} folk={y.folk_taboos}
              current={Number(y.label) === lc.current_year} selected={Number(y.label) === selYear}
              colRef={Number(y.label) === selYear ? syRef : undefined}
              onClick={() => selectYear(Number(y.label))} />
          ))}
        </LuckStrip>
      )}

      {selYear != null && (() => {
        // 선택한 해의 세운 기둥 — 현재 대운의 세운에서 먼저 찾고, 없으면 대운표 전체에서 찾는다.
        // 2026-09-22 월운 하단 펼침 → 2026-10-17 세운 스트립 바로 아래 접이식(데굴님 지시). 삼재·흉방만.
        const y =
          sewoon.find((p) => Number(p.label) === selYear)
          ?? lc.daewoon_table.flatMap((d) => d.sewoon ?? []).find((p) => Number(p.label) === selYear);
        if (!y || (!y.samjae && (y.folk_taboos ?? []).length === 0)) return null;
        return (
          <Collapsible title={`${selYear}년 세운 ${y.stem}${y.branch} 상세(삼재·흉방)`} className="mt-2">
            <SelectedYearNote pillar={y} bare />
          </Collapsible>
        );
      })()}

      {selYear != null && (
        <LuckStrip label="월운" hint="선택 시 간지달력으로 이동합니다">
          {loadingYear === selYear && months.length === 0 ? (
            <span className="py-4 text-[11px] text-gray-400">월운 불러오는 중…</span>
          ) : (
            [...months].reverse().map((m) => (
              <LuckCol key={m.label} topLabel={`${Number(m.label.slice(5))}월`} stem={m.stem} branch={m.branch}
                stemEl={m.stem_effect?.element} branchEl={m.branch_effect?.element}
                stemGod={m.stem_ten_god} branchGod={m.branch_ten_god} unseong={m.twelve_unseong}
                sinsal={m.luck_sinsal}
                current={m.label === curMonthLabel}
                colRef={m.label === curMonthLabel ? moRef : undefined}
                onClick={() => selectMonth(m.label)} />
            ))
          )}
        </LuckStrip>
      )}
      {selYear != null && (
        <PatternTimelinePanel tl={timelineCache[selYear] ?? null} loading={loadingTimeline === selYear} />
      )}

    </Card>
  );
}
