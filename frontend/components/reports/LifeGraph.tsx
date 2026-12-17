"use client";

// 인생 그래프(총운 2부 첫 화면, 2026-11-07) — 백엔드 엔진이 확정한 대운 곡선·세운 선·주요
// 이벤트 마커를 인라인 SVG로 그린다. 차트 라이브러리 없이 동작하며, 값은 재계산하지 않는다.

export interface LifeGraphMarker {
  year: number;
  age: number;
  ganji: string;
  kind: string; // romance | marriage | job | career_change | relocation | wealth_gain | crisis_health | crisis_money
  kind_ko: string;
  event_key: string;
  score: number;
  tone: string;
  daewoon_index: number;
  risk_backed?: boolean;
  note?: string;
}

export interface LifeGraphDaewoon {
  index: number;
  ganji: string;
  stem_ten_god: string;
  branch_ten_god: string;
  start_age: number;
  end_age: number;
  start_year: number;
  end_year: number;
  score: number;
  label: string;
  status: string; // past | current | future | unknown
  partner_star_daewoon?: boolean; // 배우자성 대운(통설 라벨)
  // 굵은 선(흐름선)의 값. trend_basis 가 "stage_blend"(2026-12-17~)이면 운 점수와 일간 기준 12운성
  // 높이의 평균, 없으면 종전 규격(운 점수와 운 지지 사계절 온도 점수의 평균)으로 저장된 리포트다.
  trend_score?: number;
  trend_delta?: number | null; // 직전 구간 대비 차이
  trend?: string; // 상승 | 하강 | 보합 | 시작
  // good(좋은 흐름) | hard(힘든 흐름) — 대운 칸 배경색 두 패턴(흐름 값의 부호).
  flow?: string;
  flow_ko?: string;
  stage?: string; // 대운 지지의 12운성(새 규격)
  side?: string; // out(밖에서 움직이는 때) | in(안에서 다지는 때)
  climate?: number | null; // 종전 규격 저장분 전용(조후 점수)
  markers: LifeGraphMarker[];
}

export interface LifeGraphYear {
  year: number;
  age: number;
  ganji: string;
  score: number;
  label: string;
  climate?: number | null; // 종전 규격 저장분 전용
}

export interface LifeGraphPreDaewoon {
  ganji: string; // 월주 — 첫 대운 전 유년은 월주를 운처럼 본다(통설)
  start_age: number;
  end_age: number;
  start_year: number;
  end_year: number;
  score: number;
  label: string;
  climate?: number | null; // 종전 규격 저장분 전용
  trend_score?: number;
  flow?: string;
  flow_ko?: string;
  stage?: string;
  side?: string;
}

export interface LifeGraphWindow {
  kind: string;
  kind_ko: string;
  start_year: number;
  end_year: number;
  start_age: number;
  end_age: number;
  peak_year: number;
  peak_score: number;
  years_count: number;
}

export interface LifeGraphData {
  birth_year: number;
  end_year: number;
  current_daewoon_index?: number | null;
  daewoons: LifeGraphDaewoon[];
  years: LifeGraphYear[];
  markers: LifeGraphMarker[];
  positive_windows?: LifeGraphWindow[]; // 오늘 이후 긍정 창(결혼·취업·이직·재물 유입·이사)
  today_year?: number | null; // 오늘 연도 — '오늘' 세로선
  pre_daewoon?: LifeGraphPreDaewoon | null;
  // "stage_blend" = 굵은 선은 운 점수와 12운성 높이의 평균, 배경색은 그 부호. 없으면 종전 규격.
  trend_basis?: string;
  trend_peak?: string | null;
  trend_low?: string | null;
  trend_baseline?: string | null;
  climate_axis?: string; // 종전 규격 저장분 전용(아래 세 필드도)
  climate_need_ko?: string;
  climate_baseline_daewoon?: string | null;
  climate_peak_daewoon?: string | null;
}

const TREND_SYMBOL: Record<string, string> = { 상승: "↗", 하강: "↘", 보합: "→" };

const MARKER_STYLE: Record<string, { symbol: string; color: string }> = {
  romance: { symbol: "♡", color: "#f472b6" },
  marriage: { symbol: "♥", color: "#d946ef" },
  job: { symbol: "●", color: "#2563eb" },
  career_change: { symbol: "➤", color: "#0891b2" },
  relocation: { symbol: "⌂", color: "#16a34a" },
  wealth_gain: { symbol: "◆", color: "#ca8a04" },
  crisis_health: { symbol: "✚", color: "#dc2626" },
  crisis_money: { symbol: "₩", color: "#ea580c" },
};
const KIND_ORDER = [
  "romance",
  "marriage",
  "job",
  "career_change",
  "relocation",
  "wealth_gain",
  "crisis_health",
  "crisis_money",
];

/** 마커 메모의 화면 표기 — 엔진 메모는 LLM 입력용이라 그대로 보이면 군더더기다(2026-11-07).
 *  결혼 2축 메모('인연 창 ○ · 운의 결 …')는 '결' 열이 이미 담당하므로 숨기고, 미성년 메모만 짧게. */
function displayNote(note?: string): string {
  if (!note) return "";
  if (note.startsWith("인연 창")) return "";
  if (note.startsWith("미성년")) return " — 가족 단위로 읽기";
  return ` — ${note}`;
}

/** 데이터 형태가 맞는지 최소 검증 — 아니면 그리지 않는다(마크다운 본문만 표시). */
export function isLifeGraphData(v: unknown): v is LifeGraphData {
  if (!v || typeof v !== "object") return false;
  const d = v as Partial<LifeGraphData>;
  return (
    typeof d.birth_year === "number" &&
    typeof d.end_year === "number" &&
    Array.isArray(d.daewoons) &&
    Array.isArray(d.years) &&
    Array.isArray(d.markers)
  );
}

export function LifeGraph({ data }: { data: LifeGraphData }) {
  const W = 920;
  const H = 300;
  const padL = 36;
  const padR = 16;
  const padT = 44;
  const padB = 54;
  const ageMin = 0;
  const ageMax = Math.max(1, data.end_year - data.birth_year);
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;
  const x = (age: number) => padL + ((age - ageMin) / (ageMax - ageMin)) * plotW;

  // 굵은 선 — 구간 마디: [대운 전 유년(월주)] + 대운들, 각 구간 가운데 나이에 trend_score.
  // 새 규격(2026-12-17, trend_basis "stage_blend")은 운 점수와 12운성 높이의 평균이라 마디 옆에
  // 그 대운의 12운성 이름을 적는다. 종전 저장분은 운 점수·사계절 온도 평균이라 범례를 가른다.
  const motionBasis = data.trend_basis === "stage_blend";
  const trendNodes: { age: number; v: number; stage?: string }[] = [];
  if (data.pre_daewoon && typeof data.pre_daewoon.trend_score === "number") {
    trendNodes.push({
      age: (data.pre_daewoon.start_age + data.pre_daewoon.end_age + 1) / 2,
      v: data.pre_daewoon.trend_score,
      stage: data.pre_daewoon.stage,
    });
  }
  for (const d of data.daewoons) {
    if (typeof d.trend_score === "number") {
      trendNodes.push({
        age: Math.min((d.start_age + d.end_age + 1) / 2, ageMax),
        v: d.trend_score,
        stage: d.stage,
      });
    }
  }
  const scores = [
    ...data.years.map((y) => y.score),
    ...data.daewoons.map((d) => d.score),
    ...trendNodes.map((n) => n.v),
  ];
  const sMin = scores.length ? Math.min(...scores) : -1;
  const sMax = scores.length ? Math.max(...scores) : 1;
  const span = sMax - sMin || 1;
  const y = (s: number) => padT + (1 - (s - sMin) / span) * plotH;
  const yZero = sMin <= 0 && sMax >= 0 ? y(0) : null;

  // 마디의 12운성 이름 자리 — 기준선 위 마디는 위에, 아래 마디는 아래에 쓰되, 그림 맨 위(대운 머리
  // 글자)나 맨 아래(대운 칸의 흐름 글자)에 닿는 마디는 안쪽으로 뒤집는다.
  const stageLabelY = (v: number) => {
    const py = y(v);
    const above = py - 6;
    const below = py + 13;
    if (v >= 0) return above < padT + 9 ? below : above;
    return below > padT + plotH - 17 ? above : below;
  };

  const yearPath = data.years
    .map((p, i) => `${i === 0 ? "M" : "L"}${x(p.age).toFixed(1)},${y(p.score).toFixed(1)}`)
    .join(" ");
  const trendPath =
    trendNodes.length >= 2
      ? trendNodes.map((n, i) => `${i === 0 ? "M" : "L"}${x(n.age).toFixed(1)},${y(n.v).toFixed(1)}`).join(" ")
      : "";

  const current = data.current_daewoon_index ?? null;
  const kindsPresent = KIND_ORDER.filter((k) => data.markers.some((m) => m.kind === k));

  return (
    <figure className="my-3 print:break-inside-avoid">
      <div className="overflow-x-auto">
        <svg
          viewBox={`0 0 ${W} ${H}`}
          role="img"
          aria-label="인생 그래프 — 대운 흐름과 주요 이벤트 시기"
          className="min-w-[640px] w-full"
        >
          <defs>
            <pattern id="hardFlow" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
              <rect width="6" height="6" fill="#f3f4f6" />
              <line x1="0" y1="0" x2="0" y2="6" stroke="#d1d5db" strokeWidth="2" />
            </pattern>
          </defs>
          {/* 대운 칸 배경 — 흐름 두 패턴, 현재 대운은 테두리 강조 */}
          {data.daewoons.map((d) => {
            const x0 = x(d.start_year - data.birth_year);
            const x1 = x(Math.min(d.end_year + 1 - data.birth_year, ageMax));
            // 두 패턴(2026-11-08): 좋은 흐름 = 연녹 채움, 힘든 흐름 = 연회색 빗금. 밝기 그라데이션 없음.
            const flow = d.flow ?? (typeof d.trend_score === "number" ? (d.trend_score >= 0 ? "good" : "hard") : d.score >= 0 ? "good" : "hard");
            const fill = flow === "good" ? "#dcfce7" : "url(#hardFlow)";
            return (
              <g key={d.index}>
                <rect
                  x={x0}
                  y={padT}
                  width={Math.max(0, x1 - x0)}
                  height={plotH}
                  fill={fill}
                  stroke={current === d.index ? "#111827" : "#ffffff"}
                  strokeWidth={current === d.index ? 2 : 1}
                />
                <text
                  x={(x0 + x1) / 2}
                  y={padT + plotH - 6}
                  textAnchor="middle"
                  fontSize="9"
                  fill={flow === "good" ? "#166534" : "#6b7280"}
                >
                  {d.flow_ko ?? (flow === "good" ? "좋은 흐름" : "힘든 흐름")}
                </text>
                <text
                  x={(x0 + x1) / 2}
                  y={padT - 22}
                  textAnchor="middle"
                  fontSize="11"
                  fill="#374151"
                >
                  {d.ganji}
                  {d.partner_star_daewoon ? " ♥" : ""}
                </text>
                <text
                  x={(x0 + x1) / 2}
                  y={padT - 9}
                  textAnchor="middle"
                  fontSize="9"
                  fill="#6b7280"
                >
                  {d.start_age}–{d.end_age}세{current === d.index ? " · 현재" : ""}
                  {d.trend && TREND_SYMBOL[d.trend] ? ` ${TREND_SYMBOL[d.trend]}` : ""}
                </text>
              </g>
            );
          })}
          {/* 0선 */}
          {yZero !== null && (
            <g>
              <line x1={padL} x2={W - padR} y1={yZero} y2={yZero} stroke="#9ca3af" strokeDasharray="4 3" />
              <text x={W - padR - 2} y={yZero - 3} textAnchor="end" fontSize="9" fill="#6b7280">
                보통선
              </text>
            </g>
          )}
          {/* 세운 선 */}
          {yearPath && <path d={yearPath} fill="none" stroke="#1f2937" strokeWidth={1.2} opacity={0.85} />}
          {/* 굵은 선 — 구간(대운 전 유년 + 대운)마다 한 마디. 새 규격은 마디 위에 12운성 이름 */}
          {trendPath && (
            <g>
              <path d={trendPath} fill="none" stroke="#2563eb" strokeWidth={2.2} strokeLinejoin="round" opacity={0.95} />
              {trendNodes.map((n, i) => (
                <g key={i}>
                  <circle cx={x(n.age)} cy={y(n.v)} r={2.6} fill="#2563eb" />
                  {motionBasis && n.stage && (
                    <text
                      x={x(n.age)}
                      y={stageLabelY(n.v)}
                      textAnchor="middle"
                      fontSize="9"
                      fill="#2563eb"
                    >
                      {n.stage}
                    </text>
                  )}
                </g>
              ))}
            </g>
          )}
          {/* 오늘 — 지난 시기와 앞으로의 시기를 가르는 세로선 */}
          {typeof data.today_year === "number" &&
            data.today_year - data.birth_year >= ageMin &&
            data.today_year - data.birth_year <= ageMax && (
              <g>
                <line
                  x1={x(data.today_year - data.birth_year)}
                  x2={x(data.today_year - data.birth_year)}
                  y1={padT}
                  y2={padT + plotH}
                  stroke="#111827"
                  strokeWidth={1}
                  strokeDasharray="2 2"
                />
                <text
                  x={x(data.today_year - data.birth_year) + 3}
                  y={padT + 10}
                  fontSize="9"
                  fill="#111827"
                >
                  오늘
                </text>
              </g>
            )}
          {/* 마커 */}
          {data.markers.map((m, i) => {
            const st = MARKER_STYLE[m.kind] ?? { symbol: "•", color: "#111827" };
            const yr = data.years.find((p) => p.year === m.year);
            const my = yr ? y(yr.score) : padT + plotH / 2;
            const stack = data.markers.filter((o) => o.year === m.year && KIND_ORDER.indexOf(o.kind) < KIND_ORDER.indexOf(m.kind)).length;
            return (
              <g key={`${m.year}-${m.kind}-${i}`}>
                <line x1={x(m.age)} x2={x(m.age)} y1={my} y2={padT + plotH} stroke={st.color} strokeWidth={0.6} opacity={0.5} />
                <text
                  x={x(m.age)}
                  y={my - 8 - stack * 13}
                  textAnchor="middle"
                  fontSize="13"
                  fill={st.color}
                  fontWeight="bold"
                >
                  {st.symbol}
                </text>
              </g>
            );
          })}
          {/* 나이 눈금 */}
          {Array.from({ length: Math.floor(ageMax / 10) + 1 }, (_, k) => k * 10).map((age) => (
            <g key={age}>
              <line x1={x(age)} x2={x(age)} y1={padT + plotH} y2={padT + plotH + 4} stroke="#6b7280" />
              <text x={x(age)} y={padT + plotH + 16} textAnchor="middle" fontSize="10" fill="#4b5563">
                {age}세
              </text>
              <text x={x(age)} y={padT + plotH + 28} textAnchor="middle" fontSize="9" fill="#9ca3af">
                {data.birth_year + age}
              </text>
            </g>
          ))}
          {/* 세로축 라벨 */}
          <text x={padL - 4} y={padT + 10} textAnchor="end" fontSize="9" fill="#6b7280">좋음</text>
          <text x={padL - 4} y={padT + plotH} textAnchor="end" fontSize="9" fill="#6b7280">부담</text>
        </svg>
      </div>
      <figcaption className="mt-1 flex flex-wrap gap-x-3 gap-y-1 text-xs text-gray-600">
        <span>대운 칸 배경색 = 그 대운의 흐름(연녹 = 좋은 흐름, 회색 빗금 = 힘든 흐름) · 가는 선 = 해마다의 운</span>
        {trendPath && motionBasis && (
          <span style={{ color: "#2563eb" }}>
            굵은 선 = 대운 흐름(대운마다 운세와 12운성의 기운을 합친 값이고, 점 옆 글자는 그 대운의 12운성이에요
            {data.pre_daewoon ? `. 첫 대운 전 ${data.pre_daewoon.start_age}–${data.pre_daewoon.end_age}세는 월주 ${data.pre_daewoon.ganji} 기준` : ""}
            {data.trend_baseline ? `. ${data.trend_baseline}에서 보통선 도달` : ". 보통선 미도달"}
            {data.trend_peak ? `, ${data.trend_peak} 최고` : ""}. ↗↘→ = 직전 대운과 견준 흐름)
          </span>
        )}
        {trendPath && !motionBasis && (
          <span style={{ color: "#2563eb" }}>
            굵은 선 = 추세선(구간마다 대운 운세와 조후를 합친 값
            {data.pre_daewoon ? `, 첫 대운 전 ${data.pre_daewoon.start_age}–${data.pre_daewoon.end_age}세는 월주 ${data.pre_daewoon.ganji} 기준` : ""}
            {data.trend_baseline ? ` — ${data.trend_baseline}에서 보통선 도달` : " — 보통선 미도달"}
            {data.trend_peak ? `, ${data.trend_peak} 최고` : ""}, ↗↘→ = 대운 추세)
          </span>
        )}
        {kindsPresent.map((k) => (
          <span key={k} style={{ color: MARKER_STYLE[k].color }}>
            {MARKER_STYLE[k].symbol} {data.markers.find((m) => m.kind === k)?.kind_ko}
          </span>
        ))}
      </figcaption>
      {/* 마커 표 — 그림과 같은 값, 인쇄·접근성용 */}
      {data.markers.length > 0 && (
        <table className="mt-2 w-full text-xs">
          <thead>
            <tr className="bg-gray-50">
              <th className="border px-2 py-1 text-left">시기</th>
              <th className="border px-2 py-1 text-left">이벤트</th>
              <th className="border px-2 py-1 text-left">결</th>
              <th className="border px-2 py-1 text-left">대운</th>
            </tr>
          </thead>
          <tbody>
            {data.markers.map((m, i) => {
              const dw = data.daewoons.find((d) => d.index === m.daewoon_index);
              return (
                <tr key={`${m.year}-${m.kind}-${i}`}>
                  <td className="border px-2 py-1">{m.year}년 · 만 {m.age}세 · {m.ganji}</td>
                  <td className="border px-2 py-1">
                    <span style={{ color: MARKER_STYLE[m.kind]?.color }}>{MARKER_STYLE[m.kind]?.symbol}</span>{" "}
                    {m.kind_ko}
                    {m.risk_backed ? " (주의 신호 동반)" : ""}
                    {displayNote(m.note)}
                  </td>
                  <td className="border px-2 py-1">{m.tone}</td>
                  <td className="border px-2 py-1">{dw ? `${dw.ganji} ${dw.start_age}–${dw.end_age}세` : "-"}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
      {/* 앞으로의 긍정 창 — 마커 상한과 무관한 게이트 통과 연도 묶음(가장 가까운 창부터) */}
      {(data.positive_windows?.length ?? 0) > 0 && (
        <div className="mt-2 text-xs text-gray-700">
          <div className="font-medium">앞으로 기대할 시기</div>
          <ul className="mt-1 list-disc pl-4">
            {KIND_ORDER.filter((k) => data.positive_windows!.some((w) => w.kind === k)).map((k) => {
              const ws = data.positive_windows!.filter((w) => w.kind === k).slice(0, 3);
              return (
                <li key={k}>
                  <span style={{ color: MARKER_STYLE[k]?.color }}>{MARKER_STYLE[k]?.symbol}</span>{" "}
                  {ws[0].kind_ko}:{" "}
                  {ws
                    .map((w) =>
                      w.start_year === w.end_year
                        ? `${w.start_year}년(만 ${w.start_age}세)`
                        : `${w.start_year}–${w.end_year}년(만 ${w.start_age}–${w.end_age}세)`,
                    )
                    .join(" · ")}
                </li>
              );
            })}
          </ul>
        </div>
      )}
    </figure>
  );
}
