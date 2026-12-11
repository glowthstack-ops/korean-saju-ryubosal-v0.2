"use client";

// 테마사주 생성 전 확인 팝업(2026-12-11 데굴님 승인) — 테마·기간·명식(·상대·관계) 선택이 맞는지
// 사용자가 점검하는 단계. [풀이 생성 시작]을 눌러야 생성 요청이 나간다. 종전엔 명식 카드를
// 누르는 순간 바로 생성에 들어가, 잘못 고른 명식으로도 풀이가 만들어졌다.

import { useEffect } from "react";
import type { ThemeConfirmRow } from "@/lib/themes";

interface Props {
  /** 확인할 줄 — lib/themes.buildConfirmRows 결과. */
  rows: ThemeConfirmRow[];
  /** 생성 요청이 나가 있는 동안 true — 버튼을 잠그고 닫기를 막는다. */
  busy: boolean;
  /** 생성 요청 실패 문구. 팝업을 연 채로 보여 주고 다시 누를 수 있게 한다. */
  error: string | null;
  onConfirm: () => void;
  /** 다시 선택 — 팝업만 닫는다(생성 요청 없음). */
  onClose: () => void;
}

export function ThemeConfirmModal({ rows, busy, error, onConfirm, onClose }: Props) {
  // Esc 로 닫기 — 요청이 나가 있는 동안은 닫지 않는다.
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape" && !busy) onClose();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [busy, onClose]);

  return (
    <div
      className="fixed inset-0 z-50 flex items-end justify-center sm:items-center"
      role="dialog"
      aria-modal="true"
      aria-labelledby="theme-confirm-title"
    >
      <button
        type="button"
        aria-label="닫기"
        className="absolute inset-0 cursor-default bg-black/30"
        onClick={busy ? undefined : onClose}
      />
      <div className="relative z-10 max-h-[85vh] w-full max-w-md overflow-y-auto rounded-t-2xl bg-white p-4 shadow-xl sm:rounded-2xl">
        <div className="mb-1 flex items-center justify-between">
          <h2 id="theme-confirm-title" className="text-base font-bold text-gray-800">
            선택한 내용이 맞는지 확인해 주세요
          </h2>
          <button
            type="button"
            onClick={onClose}
            disabled={busy}
            aria-label="닫기"
            className="rounded p-1 text-gray-400 hover:bg-gray-100 disabled:opacity-40"
          >
            ✕
          </button>
        </div>
        <p className="mb-3 text-xs text-gray-500">
          아래 내용으로 풀이를 만들어요. 다르면 [다시 선택]으로 돌아가 고쳐 주세요.
        </p>
        <dl className="divide-y rounded-lg border bg-gray-50 text-sm">
          {rows.map((r) => (
            <div key={r.label} className="flex gap-3 px-3 py-2.5">
              <dt className="w-16 shrink-0 text-gray-500">{r.label}</dt>
              <dd className="min-w-0 flex-1">
                <p className="break-words font-medium text-gray-800">{r.value}</p>
                {r.sub && <p className="mt-0.5 text-xs text-gray-500">{r.sub}</p>}
              </dd>
            </div>
          ))}
        </dl>
        {error && <p className="mt-3 text-sm text-red-500">{error}</p>}
        <div className="mt-4 flex gap-2">
          <button
            type="button"
            onClick={onClose}
            disabled={busy}
            className="flex-1 rounded-lg border px-4 py-3 text-sm font-medium text-gray-700 hover:bg-gray-50 disabled:opacity-40"
          >
            다시 선택
          </button>
          <button
            type="button"
            onClick={onConfirm}
            disabled={busy}
            className="flex-1 rounded-lg bg-indigo-600 px-4 py-3 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-60"
          >
            {busy ? "풀이 생성을 시작하는 중…" : "풀이 생성 시작"}
          </button>
        </div>
      </div>
    </div>
  );
}
