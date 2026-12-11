"use client";

// 테마별 시작 — 사주(+동반자) 선택 게이트웨이 → 선택 내용 확인 팝업 → 리포트 잡 생성 →
// 폴링 페이지로 이동. 팝업에서 [풀이 생성 시작]을 눌러야 생성 요청이 나간다(2026-12-11).

import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { SubjectGateway } from "@/components/subject/SubjectGateway";
import { ThemeConfirmModal } from "@/components/themes/ThemeConfirmModal";
import {
  buildConfirmRows, buildReportSpec, themeBySlug, type CompanionChoice,
} from "@/lib/themes";
import { createReportJob } from "@/lib/subjects";
import type { ReportSpec, SubjectSummary } from "@/lib/types";

// 확인 팝업에 올린 선택 — spec 은 선택 시점에 한 번 만들어 팝업 표시와 생성 요청이 같은 값을 쓴다.
interface PendingStart {
  primary: SubjectSummary;
  companion?: CompanionChoice;
  spec: ReportSpec;
}

export default function ThemeStartPage() {
  const router = useRouter();
  const params = useParams<{ topic: string }>();
  const theme = themeBySlug(params.topic);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState<PendingStart | null>(null);
  // 한해풀이 진입 시 년도 선택 — 기본값 올해, 선택 범위 올해~+5년.
  const thisYear = new Date().getFullYear();
  const yearOptions = Array.from({ length: 6 }, (_, i) => thisYear + i);
  const [year, setYear] = useState(thisYear);

  if (!theme) {
    return <p className="text-sm text-red-500">알 수 없는 테마입니다.</p>;
  }

  // 선택 완료 — 바로 생성하지 않고 확인 팝업을 띄운다.
  function review(primary: SubjectSummary, companion?: CompanionChoice) {
    if (!theme) return;
    setError(null);
    setPending({ primary, companion, spec: buildReportSpec(theme, primary, companion, year) });
  }

  // 팝업에서 확인 — 이때만 생성 요청을 보낸다. 실패하면 팝업을 연 채로 오류를 보여 준다.
  async function start() {
    if (!pending || busy) return;
    setBusy(true);
    setError(null);
    try {
      const { job_id } = await createReportJob(pending.primary.subject_id, pending.spec);
      router.push(`/reports/${job_id}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "생성 요청 실패");
      setBusy(false);
    }
  }

  // 다시 선택 — 팝업만 닫고 방금 있던 선택 단계로 돌아간다(생성 요청 없음).
  function closeConfirm() {
    if (busy) return;
    setPending(null);
    setError(null);
  }

  return (
    <>
      <div className="space-y-3">
        <div>
          <h1 className="text-xl font-bold">
            {theme.title} <span className="text-sm font-normal text-gray-400">{theme.scope}</span>
          </h1>
          <p className="mt-1 text-sm text-gray-500">{theme.desc}</p>
        </div>
        {theme.needsYear && (
          <label className="flex items-center gap-2 rounded-lg border bg-white p-4 shadow-sm">
            <span className="text-sm font-medium">풀이할 해</span>
            <select
              value={year}
              onChange={(e) => setYear(Number(e.target.value))}
              className="rounded border px-2 py-1 text-sm"
            >
              {yearOptions.map((y) => (
                <option key={y} value={y}>
                  {y}년{y === thisYear ? " (올해)" : ""}
                </option>
              ))}
            </select>
          </label>
        )}
        <SubjectGateway
          title="사주 선택"
          returnTo={`/themes/${theme.slug}`}
          companionMode={theme.companionMode}
          onResolved={review}
        />
      </div>
      {/* 팝업은 space-y 묶음 밖에 둔다 — 안에 두면 형제 간격(margin-top)이 fixed 요소에도 걸려
          화면 맨 위에 어둡게 덮이지 않는 틈이 생긴다. */}
      {pending && (
        <ThemeConfirmModal
          rows={buildConfirmRows(theme, pending.primary, pending.companion, pending.spec)}
          busy={busy}
          error={error}
          onConfirm={start}
          onClose={closeConfirm}
        />
      )}
    </>
  );
}
