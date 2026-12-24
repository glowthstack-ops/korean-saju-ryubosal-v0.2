"use client";

// 올해의 흐름·이번 달 흐름 패널의 요약 칸(docs/17 §39, 2026-11-28).
// 데굴님 지적 "한눈에 들어오지 않게 무리하게 글자수만 늘려둔 느낌" → 패널 위쪽에 결론 한 줄 ·
// 한마디 · 세 칸(좋은 쪽 / 조심)만 두고, 종전 문장은 패널이 '자세히 보기'로 접는다.
// 세 칸은 모바일에서 세로로 쌓이고(칸마다 두 줄), 넓은 화면에서는 가로 세 칸이다.

import type { ReactNode } from "react";
import type { DailyFlowBrief } from "@/lib/daily-fortune";

/** 접어 둔 문단을 문장 단위로 나눈다 — 한 문단 341자를 그대로 펼치면 다시 읽기 어렵다. */
export function splitSentences(text: string): string[] {
  return text
    .split(/(?<=[.!?])\s+/)
    .map((s) => s.trim())
    .filter(Boolean);
}

export function FlowBrief({ brief, children }: { brief: DailyFlowBrief; children?: ReactNode }) {
  return (
    <div className="mt-3">
      <p className="text-base font-bold leading-snug text-gray-900">{brief.headline}</p>
      {/* 운 천간 역할 한 줄(docs/17 §53) — 같은 십성이어도 일간마다 오는 글자가 달라 문장이 다르다. */}
      {brief.stem_role && (
        <p className="mt-1.5 text-sm leading-snug text-gray-800">{brief.stem_role}</p>
      )}
      {brief.quip && <p className="mt-1.5 text-sm leading-snug text-amber-800">{brief.quip}</p>}
      {brief.chips.length > 0 && (
        <ul className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-3">
          {brief.chips.map((chip) => (
            <li
              key={chip.axis}
              className="flex min-w-0 gap-3 rounded-md border bg-white px-3 py-2 sm:block"
            >
              {/* 좁은 화면은 축 이름을 왼쪽에 두어 칸마다 두 줄, 넓은 화면은 위에 둔다. */}
              <p className="w-8 shrink-0 text-xs font-bold leading-5 text-gray-500 sm:mb-1 sm:w-auto">
                {chip.axis}
              </p>
              <div className="min-w-0">
                <p className="flex gap-1.5 text-sm leading-snug text-gray-800">
                  <span className="shrink-0 font-semibold text-emerald-700">좋은 쪽</span>
                  <span className="min-w-0">{chip.good}</span>
                </p>
                <p className="mt-0.5 flex gap-1.5 text-sm leading-snug text-gray-800">
                  <span className="shrink-0 font-semibold text-rose-600">조심</span>
                  <span className="min-w-0">{chip.watch}</span>
                </p>
              </div>
            </li>
          ))}
        </ul>
      )}
      {children}
    </div>
  );
}

/** 요약 칸 아래 한 줄 — 작은 머리말 + 내용. */
export function BriefLine({ label, children }: { label: string; children: ReactNode }) {
  return (
    <p className="mt-2 flex gap-2 text-sm leading-snug text-gray-800">
      <span className="shrink-0 text-xs font-semibold leading-5 text-gray-500">{label}</span>
      <span className="min-w-0">{children}</span>
    </p>
  );
}
