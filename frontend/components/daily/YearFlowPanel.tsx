"use client";

// /daily 일간 탭 아래, 이번 달 패널 위 고정 패널 — 올해의 흐름(단식, docs/17 §26).
// 제목은 2026-11-09 데굴님 "결이라는 어려운 단어는 지양" 으로 '올해의 결' → '올해의 흐름'.
// 일간 기준 올해 기운의 결만 말하고 길흉은 가르지 않는다(양면 어휘). 세운이 바뀔 때까지 같다.
// 과거 계약 보드(dict.v1.18 이하)는 year_flow 가 null 이라 패널이 없다.
//
// 2026-11-28(docs/17 §39) 요약 구조 — 데굴님 "한눈에 들어오지 않게 무리하게 글자수만 늘려둔 느낌".
// 위쪽에는 결론 한 줄 · 한마디 · 세 칸 · 시기 줄 · (걸리는 것이 있을 때만) 내 일주 줄만 두고,
// 종전 문장 전부(올해 흐름 전문 · 체감 포인트 · 올해 안의 변화 · 여러 해 흐름 · 일주별 흐름 ·
// 이런 명식이라면)는 '자세히 보기'로 접는다. 요약(brief)이 없는 보드는 종전처럼 펼쳐 그린다.

import { BriefLine, FlowBrief } from "@/components/daily/FlowBrief";
import type { DailyYearStemFlow } from "@/lib/daily-fortune";

export function YearFlowPanel({
  flow,
  myIlju,
  yearLabel,
  directionNote,
}: {
  flow: DailyYearStemFlow;
  myIlju?: string | null;
  yearLabel?: string | null;
  directionNote?: string | null;
}) {
  const brief = flow.brief ?? null;
  const myBrief = brief && myIlju ? brief.ilju_notes?.find((n) => n.ilju === myIlju) : undefined;
  const detail = <YearFlowDetail flow={flow} myIlju={myIlju} directionNote={directionNote} />;
  return (
    <section className="rounded-lg border bg-amber-50/60 p-5">
      <div className="flex flex-wrap items-baseline gap-2">
        <h2 className="text-sm font-bold text-gray-800">올해의 흐름</h2>
        {yearLabel && <span className="text-xs text-gray-500">{yearLabel}</span>}
      </div>
      {brief ? (
        <>
          <FlowBrief brief={brief}>
            {(brief.timeline ?? []).length > 0 && (
              <BriefLine label="시기">{(brief.timeline ?? []).join(" ")}</BriefLine>
            )}
            {myBrief && <BriefLine label={`내 일주 ${myBrief.ilju_ko}`}>{myBrief.note}</BriefLine>}
          </FlowBrief>
          <details className="mt-3 border-t pt-3">
            <summary className="cursor-pointer text-xs font-semibold text-gray-600">
              자세히 보기
            </summary>
            {detail}
          </details>
        </>
      ) : (
        detail
      )}
    </section>
  );
}

/** 종전 패널 본문 — 요약이 있으면 '자세히 보기' 안에, 없으면(과거 계약 보드) 그대로 그린다. */
function YearFlowDetail({
  flow,
  myIlju,
  directionNote,
}: {
  flow: DailyYearStemFlow;
  myIlju?: string | null;
  directionNote?: string | null;
}) {
  const phase = flow.phase ?? [];
  const iljuNotes = flow.ilju_notes ?? [];
  const conditions = flow.conditions ?? [];
  return (
    <>
      <p className="mt-3 text-sm leading-relaxed text-gray-700">{flow.tone}</p>
      {/* 운 기둥 안의 쌍(docs/17 §53 3층) — 올해 천간과 지지가 이 일간에게 이어지는 모양. */}
      {flow.pair_shape && (
        <p className="mt-1 text-sm leading-relaxed text-gray-700">{flow.pair_shape}</p>
      )}
      {flow.emphasis && (
        <p className="mt-1 text-sm leading-relaxed text-gray-700">{flow.emphasis}</p>
      )}
      {/* 천간 줄(docs/17 §53 2층) — 이 일간이 세운 천간과 합하거나 충하는 해에만. */}
      {flow.stem_relation && (
        <p className="mt-1 text-sm leading-relaxed text-gray-700">{flow.stem_relation}</p>
      )}
      {flow.points.length > 0 && (
        <ul className="mt-3 space-y-1">
          {flow.points.map((p) => (
            <li key={p} className="text-sm leading-relaxed text-gray-700">
              · {p}
            </li>
          ))}
        </ul>
      )}
      {/* 간여지동 달 문단("10월에는 천간과 지지가 모두 같은 성격의 글자로 …")은 2026-11-10 제거
          (데굴님 "불필요해보여", docs/17 §30). 과거 보드의 peak_months 값도 표시하지 않는다. */}
      {phase.length > 0 && (
        <div className="mt-3">
          <p className="text-xs font-semibold text-gray-500">올해 안의 변화</p>
          {phase.map((line) => (
            <p key={line} className="mt-0.5 text-sm leading-relaxed text-gray-700">
              {line}
            </p>
          ))}
        </div>
      )}
      {flow.span && (
        <div className="mt-3">
          <p className="text-xs font-semibold text-gray-500">여러 해 흐름</p>
          <p className="mt-0.5 text-sm leading-relaxed text-gray-700">{flow.span}</p>
        </div>
      )}
      {iljuNotes.length > 0 && (
        <div className="mt-3">
          <p className="text-xs font-semibold text-gray-500">일주별 흐름</p>
          <ul className="mt-1 space-y-1">
            {iljuNotes.map((n) => (
              <li key={n.ilju}>
                <details open={n.ilju === myIlju}>
                  <summary className="cursor-pointer text-sm font-semibold text-gray-700">
                    {n.ilju_ko}일주
                  </summary>
                  <p className="mt-0.5 text-sm leading-relaxed text-gray-700">{n.note}</p>
                </details>
              </li>
            ))}
          </ul>
        </div>
      )}
      {conditions.length > 0 && (
        <div className="mt-3">
          <p className="text-xs font-semibold text-gray-500">이런 명식이라면</p>
          <ul className="mt-1 space-y-1">
            {conditions.map((line) => (
              <li key={line} className="text-sm leading-relaxed text-gray-700">
                · {line}
              </li>
            ))}
          </ul>
        </div>
      )}
      {directionNote && (
        <p className="mt-3 border-t pt-3 text-xs leading-relaxed text-gray-500">{directionNote}</p>
      )}
    </>
  );
}
