"use client";

// /daily 일간 탭과 일주 카드 사이 고정 패널 — 이번 달 흐름(천간 공통 + 일주별).
// 월운 간지가 바뀔 때까지 같은 내용이라 오늘 카드와 영역을 나눈다.
// 제목에 월 이름·기간을 붙이고(입절 전 주에 지난달 내용을 '이번 달'로 읽는 혼동 방지, docs/17 §25-3),
// 월운 전환 7일 전부터는 다음 달 미리보기를 한 줄 더 보여 준다.
// 일주별 흐름은 6일주 전부(관계 문장 또는 자리 문장, dict.v1.20 §27) — 내 일주만 펼치고 나머지는 접어 둔다.
// 과거 계약(v1.19 이전) 보드는 관계가 있는 일주만이라 빈 목록 안내가 남아 있다.
//
// 2026-11-28(docs/17 §39) 요약 구조 — 종전에는 천간 공통 흐름이 문장 12개(341자)가 붙은 한 문단
// 이었다. 위쪽에는 결론 한 줄 · 한마디 · 세 칸 · 이번 달 할 일 · 내 일주 줄만 두고, 종전 문단
// (문장 단위로 줄을 나눔)·일주별 흐름 전체·다음 달 미리보기는 '자세히 보기'로 접는다. 요약(brief)이
// 없는 보드는 종전처럼 펼쳐 그린다.

import { BriefLine, FlowBrief, splitSentences } from "@/components/daily/FlowBrief";
import type { DailyMonthStemFlow } from "@/lib/daily-fortune";

export function MonthFlowPanel({
  flow,
  myIlju,
  monthLabel,
  nextMonthLabel,
}: {
  flow: DailyMonthStemFlow;
  myIlju: string | null;
  monthLabel?: string | null;
  nextMonthLabel?: string | null;
}) {
  const brief = flow.brief ?? null;
  const myNote = myIlju ? flow.ilju_notes.find((n) => n.ilju === myIlju) : undefined;
  const detail = (
    <MonthFlowDetail
      flow={flow}
      myIlju={myIlju}
      nextMonthLabel={nextMonthLabel}
      split={brief !== null}
    />
  );
  return (
    <section className="rounded-lg border bg-gray-50 p-5">
      <div className="flex flex-wrap items-baseline gap-2">
        <h2 className="text-sm font-bold text-gray-800">이번 달 흐름</h2>
        {monthLabel && <span className="text-xs text-gray-500">{monthLabel}</span>}
      </div>
      {brief ? (
        <>
          <FlowBrief brief={brief}>
            {brief.action && <BriefLine label="할 일">{brief.action}</BriefLine>}
            {myNote && <BriefLine label={`내 일주 ${myNote.ilju_ko}`}>{myNote.note}</BriefLine>}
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

/** 종전 패널 본문 — 요약이 있으면 '자세히 보기' 안에(문단은 문장 단위 줄), 없으면 그대로 그린다. */
function MonthFlowDetail({
  flow,
  myIlju,
  nextMonthLabel,
  split,
}: {
  flow: DailyMonthStemFlow;
  myIlju: string | null;
  nextMonthLabel?: string | null;
  split: boolean;
}) {
  const myNote = myIlju ? flow.ilju_notes.find((n) => n.ilju === myIlju) : undefined;
  const conditions = flow.conditions ?? [];
  return (
    <>
      <div className="mt-3">
        <p className="text-xs font-semibold text-gray-500">천간 공통 흐름</p>
        {/* 운 기둥 안의 쌍(docs/17 §53 3층) — 이번 달 천간과 지지가 이 일간에게 이어지는 모양. */}
        {flow.pair_shape && (
          <p className="mt-1 text-sm leading-relaxed text-gray-700">{flow.pair_shape}</p>
        )}
        {split ? (
          <ul className="mt-1 space-y-1">
            {splitSentences(flow.common).map((line) => (
              <li key={line} className="text-sm leading-relaxed text-gray-700">
                · {line}
              </li>
            ))}
          </ul>
        ) : (
          <p className="mt-0.5 text-sm leading-relaxed text-gray-700">{flow.common}</p>
        )}
        {flow.same_group_note && (
          <p className="mt-1 text-sm leading-relaxed text-gray-700">{flow.same_group_note}</p>
        )}
        {/* 천간 줄(docs/17 §53 2층) — 이 일간이 월운 천간과 합하거나 충하는 달에만. */}
        {flow.stem_relation && (
          <p className="mt-1 text-sm leading-relaxed text-gray-700">{flow.stem_relation}</p>
        )}
      </div>
      <div className="mt-3">
        <p className="text-xs font-semibold text-gray-500">일주별 흐름</p>
        {flow.ilju_notes.length === 0 ? (
          <p className="mt-0.5 text-sm leading-relaxed text-gray-500">
            이번 달은 일주별로 갈리는 흐름이 없어요. 천간 공통 흐름 그대로예요.
          </p>
        ) : (
          <ul className="mt-1 space-y-1">
            {flow.ilju_notes.map((n) => (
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
        )}
        {myIlju && flow.ilju_notes.length > 0 && !myNote && (
          <p className="mt-1 text-xs text-gray-500">
            내 일주는 이번 달 천간 공통 흐름 그대로예요.
          </p>
        )}
      </div>
      {/* 조건 줄(docs/17 §52) — 대운처럼 일주만으로 알 수 없는 조건이 붙는 줄. 있는 달에만. */}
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
      {flow.next_preview && (
        <div className="mt-3 border-t pt-3">
          <p className="text-xs font-semibold text-gray-500">
            다음 달 미리보기{nextMonthLabel ? ` · ${nextMonthLabel}` : ""}
          </p>
          <p className="mt-0.5 text-sm leading-relaxed text-gray-700">{flow.next_preview}</p>
        </div>
      )}
    </>
  );
}
