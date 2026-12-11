"use client";

// 사주목록(관리) — 별명·생년월일시·용신/물상 등록여부 표시, 추가/수정/삭제.
// 카드의 '추가 정보·캘리브레이션'은 설정 화면의 사주별 입력 영역(/settings?subject=)으로 보낸다.
// 삭제는 스낵바 '되돌리기'로 취소 가능(미취소 시 일정 시간 후 실제 삭제 반영).
// 선택된 카드에는 만세력·테마사주·AI채팅상담 이동 버튼을 카드 내부에 인라인으로 보여준다(딤드 레이어 없음).
// 비로그인 진입(URL 직접 입력)은 안내 없이 홈으로 돌려보내며 사이드바(계정 패널)를 연다.

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { useAuth } from "@/components/providers/AuthProvider";
import { useGnb } from "@/components/providers/GnbProvider";
import { useSelectedSubject } from "@/components/providers/SelectedSubjectProvider";
import { RelationPicker } from "@/components/subject/RelationPicker";
import { SubjectCard } from "@/components/subject/SubjectCard";
import { kindForRelation } from "@/lib/relations";
import { deleteSubject, listSubjects, updateSubject } from "@/lib/subjects";
import type { SubjectSummary } from "@/lib/types";

const UNDO_MS = 5000;

// 선택 카드에서 바로 이동할 서비스(선택 사주는 SelectedSubjectProvider가 보관).
// 만세력은 게이트웨이(사주 재선택)를 거치지 않고 그 사주의 결과 페이지로 직행한다(데굴님 지시 2026-10-10).
const SERVICE_LINKS: readonly { href: (subjectId: string) => string; label: string }[] = [
  { href: (id) => `/manse/result?subject=${id}`, label: "만세력" },
  { href: () => "/themes", label: "테마사주" },
  { href: () => "/chat", label: "AI채팅상담" },
];

export default function SajusPage() {
  const router = useRouter();
  const { ready, isLoggedIn } = useAuth();
  const { openGnb } = useGnb();
  const { selected, setSelected, reconcile } = useSelectedSubject();
  const [subjects, setSubjects] = useState<SubjectSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState<SubjectSummary | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  // '나와의 관계' 설정 시트(2026-10-14) — 대상 카드와 저장 상태.
  const [relationTarget, setRelationTarget] = useState<SubjectSummary | null>(null);
  const [relationSaving, setRelationSaving] = useState(false);

  const load = useCallback(() => {
    listSubjects()
      .then((list) => {
        setSubjects(list);
        // 서버 진실과 대조 — 목록에 없는(삭제됐거나 이전 로그인의) 선택을 정리한다.
        reconcile(list.map((s) => s.subject_id));
      })
      .catch((e) => setError(e instanceof Error ? e.message : "목록을 불러오지 못했습니다."));
  }, [reconcile]);

  useEffect(() => {
    if (isLoggedIn) load();
    else setSubjects([]);
  }, [isLoggedIn, load]);

  // 비로그인 확정 시 홈으로 이동 + 사이드바 열기(로그인 항목이 바로 보이도록).
  useEffect(() => {
    if (ready && !isLoggedIn) {
      router.replace("/");
      openGnb();
    }
  }, [ready, isLoggedIn, router, openGnb]);

  // 실제 삭제 커밋(타이머 만료 또는 다른 삭제 시작 시).
  const commitDelete = useCallback((s: SubjectSummary) => {
    deleteSubject(s.subject_id).catch(() => load());
    if (selected?.subjectId === s.subject_id) setSelected(null);
  }, [load, selected, setSelected]);

  const startDelete = useCallback(
    (s: SubjectSummary) => {
      if (timer.current) clearTimeout(timer.current);
      if (pending) commitDelete(pending); // 직전 보류 건 즉시 확정
      setSubjects((prev) => (prev ? prev.filter((x) => x.subject_id !== s.subject_id) : prev));
      setPending(s);
      timer.current = setTimeout(() => {
        commitDelete(s);
        setPending(null);
      }, UNDO_MS);
    },
    [pending, commitDelete],
  );

  const undo = useCallback(() => {
    if (timer.current) clearTimeout(timer.current);
    if (pending) setSubjects((prev) => (prev ? [...prev, pending] : [pending]));
    setPending(null);
  }, [pending]);

  // 관계 저장 — 전체 upsert 페이로드(서버가 관계→kind 파생·본인 유일성 적용). 저장 후 목록 재조회.
  const saveRelation = useCallback(
    async (relation: string | null, aliases: string[]) => {
      if (!relationTarget) return;
      setRelationSaving(true);
      try {
        await updateSubject(relationTarget.subject_id, {
          kind: kindForRelation(relation, relationTarget.kind),
          label: relationTarget.label,
          birth: relationTarget.birth,
          gender: relationTarget.gender,
          relation_to_user: relation,
          aliases,
          is_minor: relationTarget.is_minor,
          subscribed: relationTarget.subscribed,
        });
        setRelationTarget(null);
        load();
      } catch (e) {
        setError(e instanceof Error ? e.message : "관계를 저장하지 못했습니다.");
      } finally {
        setRelationSaving(false);
      }
    },
    [relationTarget, load],
  );

  if (!ready || !isLoggedIn) return null;

  return (
    <>
      <div className="space-y-4">
        <div className="flex items-center justify-between">
          <h1 className="text-xl font-bold">사주목록</h1>
          <Link
            href="/onboarding?mode=add&next=/sajus"
            className="rounded bg-gray-800 px-3 py-1.5 text-sm text-white"
          >
            + 사주 추가
          </Link>
        </div>

        {error && <p className="text-sm text-red-500">{error}</p>}
        {subjects === null ? (
          <p className="text-sm text-gray-500">불러오는 중…</p>
        ) : subjects.length === 0 ? (
          <p className="rounded-lg bg-white p-6 text-sm text-gray-500 shadow-sm">
            등록된 사주가 없어요. 위 &lsquo;사주 추가&rsquo;로 시작해 보세요.
          </p>
        ) : (
          <div className="grid gap-3 sm:grid-cols-2">
            {subjects.map((s) => (
              <SubjectCard
                key={s.subject_id}
                subject={s}
                active={selected?.subjectId === s.subject_id}
                onSelect={(picked) => setSelected({ subjectId: picked.subject_id, label: picked.label })}
                onEdit={(x) =>
                  router.push(`/onboarding?mode=edit&subject=${x.subject_id}&next=/sajus`)
                }
                onDelete={startDelete}
                onEditRelation={setRelationTarget}
                onExtra={(x) => router.push(`/settings?subject=${x.subject_id}`)}
                footer={
                  selected?.subjectId === s.subject_id ? (
                    <div>
                      <p className="mb-1 text-[11px] text-gray-400">이 사주로 보기</p>
                      <div className="grid grid-cols-3 gap-2">
                        {SERVICE_LINKS.map((l) => (
                          <Link
                            key={l.label}
                            href={l.href(s.subject_id)}
                            onClick={(e) => e.stopPropagation()}
                            className="rounded bg-gray-800 px-3 py-2 text-center text-xs text-white hover:bg-gray-700"
                          >
                            {l.label}
                          </Link>
                        ))}
                      </div>
                    </div>
                  ) : undefined
                }
              />
            ))}
          </div>
        )}

        {pending && (
          <div className="fixed bottom-4 left-1/2 z-50 flex -translate-x-1/2 items-center gap-3 rounded-lg bg-gray-900 px-4 py-3 text-sm text-white shadow-lg">
            <span>&lsquo;{pending.label}&rsquo; 삭제됨</span>
            <button onClick={undo} className="font-semibold text-blue-300 hover:underline">
              되돌리기
            </button>
          </div>
        )}
      </div>
      {/* 팝업은 space-y 묶음 밖에 둔다 — 안에 두면 형제 간격(margin-top)이 fixed 요소에도 걸려
          화면 맨 위 16px 가 덮이지 않고, 그 띠를 눌러도 닫히지 않는다(2026-12-11). */}
      {relationTarget && (
        <RelationPicker
          subject={relationTarget}
          others={(subjects ?? []).filter((s) => s.subject_id !== relationTarget.subject_id)}
          saving={relationSaving}
          onSave={saveRelation}
          onClose={() => setRelationTarget(null)}
        />
      )}
    </>
  );
}
