"use client";

// 설정 — 페르소나(계정 전역)와 물상해석(사주별)을 나중에 편집·삭제한다.
// ?subject=<id> 로 들어오면(사주목록 카드) 그 사주를 고른 채 '사주별 추가 정보·캘리브레이션'으로 스크롤한다.

import { useEffect, useRef, useState } from "react";
import { useAuth } from "@/components/providers/AuthProvider";
import { StepMulsang } from "@/components/onboarding/StepMulsang";
import { StepPersona } from "@/components/onboarding/StepPersona";
import { profileToBasic, summaryToProfile } from "@/lib/subject-mapping";
import {
  type ReadingFontSize,
  loadReadingFontSize,
  saveReadingFontSize,
} from "@/lib/storage";
import {
  deleteExtendedField,
  getPersona,
  getProfile,
  getSubject,
  listSubjects,
  savePersona,
  saveProfile,
} from "@/lib/subjects";
import {
  DEFAULT_PERSONA,
  type ExtendedProfile,
  type PersonaConfig,
  type SubjectSummary,
} from "@/lib/types";

// 물상 필드 → 사용자 표시 라벨(변수명 노출 방지).
const FIELD_KO: Record<string, string> = {
  occupation: "직업",
  residence: "거주지",
  marital_status: "혼인상태",
  children: "자녀",
};

export default function SettingsPage() {
  const { ready, isLoggedIn } = useAuth();
  const [persona, setPersona] = useState<PersonaConfig>(DEFAULT_PERSONA);
  const [personaSaved, setPersonaSaved] = useState(false);
  const [subjects, setSubjects] = useState<SubjectSummary[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [extended, setExtended] = useState<ExtendedProfile>({});
  const [mulsangSaved, setMulsangSaved] = useState(false);
  const [readingFont, setReadingFont] = useState<ReadingFontSize>("base");
  const [error, setError] = useState<string | null>(null);
  const subjectSectionRef = useRef<HTMLElement | null>(null);
  // ?subject= 진입 시 한 번만 스크롤한다(사주를 바꿔 고를 때마다 튀지 않게).
  const [scrollToSubject, setScrollToSubject] = useState(false);

  useEffect(() => {
    if (!isLoggedIn) return;
    getPersona().then(setPersona).catch(() => {});
    listSubjects()
      .then((list) => {
        setSubjects(list);
        // 사주목록 카드에서 넘어온 사주를 미리 고른다 — 목록에 없는 id 는 무시(추측 금지).
        const param = new URLSearchParams(window.location.search).get("subject");
        if (param && list.some((s) => s.subject_id === param)) {
          setActiveId(param);
          setScrollToSubject(true);
        }
      })
      .catch(() => {});
  }, [isLoggedIn]);

  useEffect(() => {
    if (!scrollToSubject) return;
    subjectSectionRef.current?.scrollIntoView({ block: "start" });
    setScrollToSubject(false);
  }, [scrollToSubject]);

  // 읽기 글자 크기는 기기별 표시 옵션(localStorage) — 마운트 시 1회 로드.
  useEffect(() => {
    setReadingFont(loadReadingFontSize());
  }, []);

  function changeReadingFont(value: ReadingFontSize) {
    setReadingFont(value);
    saveReadingFontSize(value); // 즉시 저장 + 채팅·뷰어 반영 이벤트 발행
  }

  useEffect(() => {
    if (!activeId) return;
    getProfile(activeId)
      .then((p) => setExtended(p.extended ?? {}))
      .catch(() => setExtended({}));
  }, [activeId]);

  async function savePersonaNow() {
    setError(null);
    try {
      await savePersona(persona);
      setPersonaSaved(true);
      setTimeout(() => setPersonaSaved(false), 2000);
    } catch (e) {
      setError(e instanceof Error ? e.message : "저장 실패");
    }
  }

  async function saveMulsang() {
    if (!activeId) return;
    setError(null);
    try {
      const [subj, prof] = await Promise.all([getSubject(activeId), getProfile(activeId)]);
      const profile = summaryToProfile(subj);
      await saveProfile(activeId, {
        basic: profileToBasic(profile, subj.label.slice(0, 10)),
        extended: Object.keys(extended).length ? extended : null,
        confirmed_yongsin: prof.confirmed_yongsin,
      });
      setMulsangSaved(true);
      setTimeout(() => setMulsangSaved(false), 2000);
    } catch (e) {
      setError(e instanceof Error ? e.message : "저장 실패");
    }
  }

  async function clearField(field: string) {
    if (!activeId) return;
    await deleteExtendedField(activeId, field).catch(() => {});
    const p = await getProfile(activeId);
    setExtended(p.extended ?? {});
  }

  if (!ready) return <p className="text-sm text-gray-500">확인 중…</p>;
  if (!isLoggedIn) {
    return (
      <section className="rounded-lg bg-white p-6 shadow-sm">
        <h1 className="text-xl font-bold">설정</h1>
        <p className="mt-2 text-sm text-gray-600">
          설정은 로그인 후 이용할 수 있어요. 좌측 메뉴(☰)에서 로그인해 주세요.
        </p>
      </section>
    );
  }

  return (
    <div className="space-y-6">
      {error && <p className="text-sm text-red-500">{error}</p>}

      <section className="space-y-3 rounded-lg bg-white p-6 shadow-sm">
        <h1 className="text-lg font-bold">글자 크기</h1>
        <div className="space-y-1.5">
          <p className="text-sm text-gray-600">읽기 글자 크기</p>
          <div className="flex gap-2">
            {(
              [
                { id: "base", label: "기본", cls: "text-sm" },
                { id: "large", label: "크게", cls: "text-base" },
                { id: "xlarge", label: "더크게", cls: "text-lg" },
              ] as const
            ).map((o) => (
              <button
                key={o.id}
                onClick={() => changeReadingFont(o.id)}
                className={`rounded border px-4 py-2 ${o.cls} ${
                  readingFont === o.id
                    ? "border-gray-900 bg-gray-900 text-white"
                    : "border-gray-300 text-gray-700 hover:bg-gray-50"
                }`}
              >
                {o.label}
              </button>
            ))}
          </div>
          <p className="text-xs text-gray-400">
            AI 채팅 상담과 테마 사주 뷰어의 글자 크기를 함께 조절합니다.
          </p>
        </div>
      </section>

      <section className="space-y-3 rounded-lg bg-white p-6 shadow-sm">
        <h1 className="text-lg font-bold">페르소나 (계정 전체 공통)</h1>
        <StepPersona value={persona} onChange={setPersona} />
        <button onClick={savePersonaNow} className="rounded bg-gray-900 px-4 py-2 text-sm text-white">
          {personaSaved ? "저장됨 ✓" : "페르소나 저장"}
        </button>
      </section>

      <section
        ref={subjectSectionRef}
        id="subject-extra"
        className="scroll-mt-4 space-y-3 rounded-lg bg-white p-6 shadow-sm"
      >
        <h1 className="text-lg font-bold">사주별 추가 정보 · 캘리브레이션</h1>
        <p className="text-xs text-gray-500">
          등록할 때 건너뛴 선택 입력(하는 일·분야·혼인 상태·거주지)과 캘리브레이션(용신 확정·현실 보정)을
          사주별로 추가 입력할 수 있어요.
        </p>
        {subjects.length === 0 ? (
          <p className="text-sm text-gray-500">등록된 사주가 없어요.</p>
        ) : (
          <>
            <select
              value={activeId ?? ""}
              onChange={(e) => setActiveId(e.target.value || null)}
              className="w-full rounded border px-2 py-1.5 text-sm"
            >
              <option value="">사주 선택</option>
              {subjects.map((s) => (
                <option key={s.subject_id} value={s.subject_id}>
                  {s.label} ({s.birth.birth_date})
                </option>
              ))}
            </select>

            {activeId && (
              <>
                <StepMulsang value={extended} onChange={setExtended} />
                <div className="flex flex-wrap gap-2 text-xs">
                  {(["occupation", "residence", "marital_status", "children"] as const).map((f) =>
                    extended[f] ? (
                      <button
                        key={f}
                        onClick={() => clearField(f)}
                        className="rounded border border-red-200 px-2 py-1 text-red-500"
                      >
                        {FIELD_KO[f]} 삭제
                      </button>
                    ) : null,
                  )}
                </div>
                <button
                  onClick={saveMulsang}
                  className="rounded bg-gray-900 px-4 py-2 text-sm text-white"
                >
                  {mulsangSaved ? "저장됨 ✓" : "물상 저장"}
                </button>
                <div className="space-y-2 border-t pt-3">
                  <a
                    href={`/manse/result?subject=${activeId}#sec-calibration`}
                    className="flex items-center justify-between rounded-lg border border-gray-300 bg-gray-50 px-4 py-3 hover:bg-gray-100"
                  >
                    <span>
                      <span className="block text-sm font-semibold">용신 확정</span>
                      <span className="mt-0.5 block text-xs text-gray-500">
                        만세력 화면의 용신 검증 문항에 답하면 용신이 확정돼요.
                      </span>
                    </span>
                    <span className="text-gray-400">›</span>
                  </a>
                  <a
                    href={`/reality-calibration?subject=${activeId}`}
                    className="flex items-center justify-between rounded-lg border border-gray-300 bg-gray-50 px-4 py-3 hover:bg-gray-100"
                  >
                    <span>
                      <span className="block text-sm font-semibold">현실 신호 캘리브레이션 추가 입력</span>
                      <span className="mt-0.5 block text-xs text-gray-500">
                        과거 실제 사건을 입력하면 풀이 정확도가 올라가요.
                      </span>
                    </span>
                    <span className="text-gray-400">›</span>
                  </a>
                </div>
              </>
            )}
          </>
        )}
      </section>
    </div>
  );
}
