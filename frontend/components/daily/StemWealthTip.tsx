// 일간 탭 아래 두 줄(docs/17 §42·§43, 2026-12-01).
// - '이 일간은 이런 사람' — 그 일간을 놀리는 한마디. 날짜마다 다른 줄이 온다(오늘의 흐름이 아니라 평소 모습).
// - '재물을 키우는 습관' — 일간만으로 정해지는 평소 행동이라 날짜와 무관하게 같다.
// 값이 없는 응답(구 서버)은 그 줄을 그리지 않는다.

import type { DailyStemTip } from "@/lib/daily-fortune";

export function StemWealthTip({ tip }: { tip?: DailyStemTip | null }) {
  if (!tip?.wealth_tip && !tip?.quip) return null;
  return (
    <div className="space-y-1 rounded bg-gray-50 px-3 py-2 text-xs leading-relaxed text-gray-600">
      {tip.quip && (
        <p className="break-keep">
          <b className="font-semibold text-gray-700">{tip.day_stem_ko} 일간은 이런 사람</b> · {tip.quip}
        </p>
      )}
      {tip.wealth_tip && (
        <p className="break-keep">
          <b className="font-semibold text-gray-700">재물을 키우는 습관</b> · {tip.wealth_tip}
        </p>
      )}
    </div>
  );
}
