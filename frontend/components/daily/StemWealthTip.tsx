// 일간 탭 아래 고정 팁 한 줄(docs/17 §42, 2026-12-01) — '재물을 키우는 습관'.
// 일간만으로 정해지는 평소 행동이라 날짜와 무관하게 같다. 팁이 없는 응답(구 서버)은 그리지 않는다.

import type { DailyStemTip } from "@/lib/daily-fortune";

export function StemWealthTip({ tip }: { tip?: DailyStemTip | null }) {
  if (!tip?.wealth_tip) return null;
  return (
    <p className="break-keep rounded bg-gray-50 px-3 py-2 text-xs leading-relaxed text-gray-600">
      <b className="font-semibold text-gray-700">재물을 키우는 습관</b> · {tip.wealth_tip}
    </p>
  );
}
