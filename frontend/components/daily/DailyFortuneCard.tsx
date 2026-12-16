"use client";

// 일주 1개의 오늘 운세 카드 — 오늘의 제안·조언·사건 3개(%게이지)·오늘의 연애(강한 신호 시)·행운 장소·로또 문구.
// 맨 아래 '이 일주는 이런 사람'(docs/17 §41·§51)은 오늘의 흐름이 아니라 일주의 평소 모습이라 선으로 나눠 둔다 —
// 그 일주만의 성향 세 문장이 날짜와 무관하게 늘 보이고(§51: 날짜로 돌리지 않는다), 상황별 줄·놀림·대하는 법은
// '더 보기'로 접는다. 성향 문장이 없는 응답(구 서버)은 그리지 않는다.

import type { DailyIljuFortune, DailyIljuScene, DailyIljuSituationKind } from "@/lib/daily-fortune";

const SLOT_ICON: Record<string, string> = { good: "🌟", caution: "⚠️", support: "🍀" };

/** 상황별 줄의 머리말 — 서버는 종류(kind)만 준다. */
const SITUATION_LABEL: Record<DailyIljuSituationKind, string> = {
  crisis: "급할 때",
  group: "무리 안에서",
  bond: "가까운 사람에게",
};

export function DailyFortuneCard({
  fortune,
  highlight = false,
  scene = null,
}: {
  fortune: DailyIljuFortune;
  highlight?: boolean;
  scene?: DailyIljuScene | null;
}) {
  // 구 서버 응답(성향 문장 칸이 없는 모양)이 섞여 와도 그리다 멈추지 않게 빈 목록으로 받는다.
  const traits = scene?.traits ?? [];
  const situations = scene?.situations ?? [];
  const teases = scene?.teases ?? [];
  return (
    <article
      id={`ilju-${fortune.ilju}`}
      className={`rounded-lg border bg-white p-5 shadow-sm ${
        highlight ? "border-gray-800" : ""
      }`}
    >
      <div className="flex items-baseline justify-between">
        <h3 className="text-base font-semibold">
          {fortune.ilju_ko}일주 <span className="text-xs text-gray-400">{fortune.ilju}</span>
        </h3>
      </div>
      <p className="mt-2 text-xs font-semibold text-gray-500">오늘의 제안</p>
      <p className="mt-0.5 whitespace-pre-line text-sm font-medium leading-relaxed">
        {fortune.headline}
      </p>
      {fortune.advice && (
        <>
          <p className="mt-2 text-xs font-semibold text-gray-500">조언</p>
          <p className="mt-0.5 whitespace-pre-line text-sm leading-relaxed text-gray-700">
            {fortune.advice}
          </p>
        </>
      )}

      <ul className="mt-3 space-y-2">
        {fortune.events.map((e) => (
          <li key={e.event_key} className="text-xs text-gray-600">
            <div className="flex items-center justify-between gap-2">
              <span>
                {SLOT_ICON[e.slot] ?? ""} {e.phrase}
              </span>
              <span className="shrink-0 font-semibold text-gray-800">{e.probability}%</span>
            </div>
            <div className="mt-1 h-1 rounded bg-gray-100">
              <div
                className={`h-1 rounded ${e.slot === "caution" ? "bg-amber-400" : "bg-gray-700"}`}
                style={{ width: `${e.probability}%` }}
              />
            </div>
          </li>
        ))}
      </ul>

      {fortune.love_line && (
        <p className="mt-3 whitespace-pre-line text-xs leading-relaxed text-gray-500">
          💕 오늘의 연애: {fortune.love_line}
        </p>
      )}
      <p className="mt-3 text-xs text-gray-500">📍 행운의 장소: {fortune.lucky_place.name}</p>
      {fortune.lotto_phrase && (
        <p className="mt-1 rounded bg-amber-50 px-2 py-1 text-xs text-amber-700">
          {fortune.lotto_phrase}
        </p>
      )}
      {scene && traits.length > 0 && (
        <div className="mt-3 border-t border-gray-100 pt-3">
          <p className="text-xs font-semibold text-gray-500">이 일주는 이런 사람</p>
          <ul className="mt-1 space-y-1 text-sm leading-relaxed text-gray-700">
            {traits.map((line) => (
              <li key={line} className="break-keep">{line}</li>
            ))}
          </ul>
          {(situations.length > 0 || teases.length > 0 || scene.how_to_treat) && (
            <details className="mt-1 text-xs text-gray-600">
              <summary className="cursor-pointer select-none text-gray-400">더 보기</summary>
              {situations.length > 0 && (
                <dl className="mt-1 space-y-1 leading-relaxed">
                  {situations.map((row) => (
                    <div key={row.kind} className="break-keep">
                      <dt className="inline font-semibold text-gray-500">
                        {SITUATION_LABEL[row.kind]}
                      </dt>
                      <dd className="inline"> · {row.text}</dd>
                    </div>
                  ))}
                </dl>
              )}
              {teases.length > 0 && (
                <>
                  <p className="mt-2 font-semibold text-gray-500">한마디로</p>
                  <ul className="mt-1 list-disc space-y-1 pl-4 leading-relaxed">
                    {teases.map((line) => (
                      <li key={line} className="break-keep">{line}</li>
                    ))}
                  </ul>
                </>
              )}
              {scene.how_to_treat && (
                <p className="mt-2 break-keep rounded bg-gray-50 px-2 py-1 leading-relaxed">
                  이렇게 대해 주세요 · {scene.how_to_treat}
                </p>
              )}
            </details>
          )}
        </div>
      )}
    </article>
  );
}
