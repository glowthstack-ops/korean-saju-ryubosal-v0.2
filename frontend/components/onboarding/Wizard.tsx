"use client";

// 온보딩 위저드 — [사주입력]→[용신확정]→[물상해석]→[페르소나]. 용신/물상/페르소나는 스킵 가능.
// mode=add(신규)·edit(수정)·oneoff(비로그인 1회성). add/edit는 백엔드 저장, oneoff는 IndexedDB.
// 페르소나는 계정 전역(account_settings)에 저장한다(사주별 아님).

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { useSelectedSubject } from "@/components/providers/SelectedSubjectProvider";
import { StepBirth } from "@/components/onboarding/StepBirth";
import { StepMulsang } from "@/components/onboarding/StepMulsang";
import { StepPersona } from "@/components/onboarding/StepPersona";
import { StepRealityCalibration } from "@/components/onboarding/StepRealityCalibration";
import { StepShell } from "@/components/onboarding/StepShell";
import { StepYongsin } from "@/components/onboarding/StepYongsin";
import {
  buildTimeOptions, profileToBasic, profileToBirthDTO, subjectEotPreference, subjectJaHourRule,
  summaryToProfile,
} from "@/lib/subject-mapping";
import {
  createSubject,
  getPersona,
  getProfile,
  getSubject,
  saveProfile,
  savePersona,
  updateSubject,
} from "@/lib/subjects";
import { kindForRelation, RELATION_OPTIONS } from "@/lib/relations";
import {
  loadEotPreference, loadJaHourRulePreference, saveProfile as saveLocalProfile,
} from "@/lib/storage";
import {
  DEFAULT_PERSONA, type ExtendedProfile, type JaHourRule, type PersonaConfig, type Profile,
} from "@/lib/types";

type Mode = "add" | "edit" | "oneoff";

interface Draft {
  profile: Profile | null;
  nickname: string;
  relation: string | null; // 나와의 관계 키(2026-10-14) — edit 는 저장값 보존, add 는 선택
  aliases: string[]; // 호칭 별칭 — edit 저장 시 보존(위저드가 지우지 않는다)
  yongsin: string | null;
  yongsinConfirmed: boolean;
  extended: ExtendedProfile;
  persona: PersonaConfig;
}

const EMPTY: Draft = {
  profile: null,
  nickname: "",
  relation: null,
  aliases: [],
  yongsin: null,
  yongsinConfirmed: false,
  extended: {},
  persona: DEFAULT_PERSONA,
};

export function Wizard({ mode, subjectId, next }: { mode: Mode; subjectId?: string; next: string }) {
  const router = useRouter();
  const { setSelected } = useSelectedSubject();
  const [step, setStep] = useState(0);
  const [draft, setDraft] = useState<Draft>(EMPTY);
  const [loaded, setLoaded] = useState(mode === "add" || mode === "oneoff");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // 신규 등록 완료 후 현실 캘리브레이션(스킵 가능) 단계에서 쓸 새 subject id.
  const [createdSubjectId, setCreatedSubjectId] = useState<string | null>(null);
  // 균시차는 사주별 속성(데굴님 확정 2026-07-13) — edit 는 저장값 보존, add 는 기기 토글 시드.
  // null 이면 미로드(add/oneoff) → 저장 시 loadEotPreference() 사용.
  const [storedEot, setStoredEot] = useState<boolean | null>(null);
  // 자시 처리 규칙도 같은 구조의 사주별 속성(2026-09-15) — edit 보존, add 는 기기 설정 시드.
  const [storedJaHourRule, setStoredJaHourRule] = useState<JaHourRule | null>(null);

  // add(로그인): 계정 페르소나를 불러와 편집 기본값으로. edit: 사주·프로필·페르소나 프리필.
  useEffect(() => {
    if (mode === "add") {
      getPersona()
        .then((p) => setDraft((d) => ({ ...d, persona: p })))
        .catch(() => {});
      return;
    }
    if (mode === "edit" && subjectId) {
      Promise.all([getSubject(subjectId), getProfile(subjectId), getPersona()])
        .then(([subj, prof, persona]) => {
          setDraft({
            profile: summaryToProfile(subj),
            nickname: subj.label,
            relation: subj.relation_to_user,
            aliases: subj.aliases,
            yongsin: prof.confirmed_yongsin,
            yongsinConfirmed: prof.confirmed_yongsin !== null,
            extended: prof.extended ?? {},
            persona,
          });
          setStoredEot(subjectEotPreference(subj)); // 수정 저장 시 사주별 균시차 보존
          setStoredJaHourRule(subjectJaHourRule(subj)); // 수정 저장 시 사주별 자시 규칙 보존
          setLoaded(true);
        })
        .catch((e) => {
          setError(e instanceof Error ? e.message : "불러오기 실패");
          setLoaded(true);
        });
    }
  }, [mode, subjectId]);

  // 신규(add)는 마지막에 현실 캘리브레이션 단계(step 4)를 더 둔다. edit/oneoff는 기존 그대로.
  const total = mode === "oneoff" ? 1 : mode === "add" ? 5 : 4;

  // dest: add 모드 바로가기(만세력/테마사주/AI채팅) 목적지 — 저장 후 캘리브레이션 단계를 건너뛰고 이동.
  // 함수형은 저장으로 생긴 subject id 가 있어야 정해지는 주소(만세력 결과)용이다.
  async function finish(d: Draft, dest?: string | ((subjectId: string) => string)) {
    if (!d.profile) return;
    setSaving(true);
    setError(null);
    try {
      if (mode === "oneoff") {
        await saveLocalProfile(d.profile);
        router.push(next);
        return;
      }
      // 균시차·자시 규칙을 birth에 영속화(사주별 속성) — 챗·리포트·간지달력이 같은 명식을 쓴다.
      // edit 는 저장된 사주별 값을 보존(기기 설정으로 덮지 않음), add 는 기기 설정을 시드로.
      const birth = profileToBirthDTO(
        d.profile,
        buildTimeOptions(
          storedEot ?? loadEotPreference(),
          storedJaHourRule ?? loadJaHourRulePreference(),
        ),
      );
      // 관계 → kind 파생(서버도 같은 규칙). 미설정이면 기존 동작(self) 유지. 별칭은 보존.
      const payload = {
        kind: kindForRelation(d.relation, "self"),
        label: d.nickname,
        birth,
        gender: d.profile.gender,
        relation_to_user: d.relation,
        aliases: d.aliases,
      };
      const subj =
        mode === "edit" && subjectId
          ? await updateSubject(subjectId, payload)
          : await createSubject(payload);
      await saveProfile(subj.subject_id, {
        basic: profileToBasic(d.profile, d.nickname),
        extended: Object.keys(d.extended).length ? d.extended : null,
        confirmed_yongsin: d.yongsinConfirmed ? d.yongsin : null,
      });
      await savePersona(d.persona);
      setSelected({ subjectId: subj.subject_id, label: subj.label });
      // 신규 등록: 바로가기(dest)면 즉시 이동, 아니면 현실 캘리브레이션(스킵 가능) 단계를 제시.
      if (mode === "add" && !dest) {
        setCreatedSubjectId(subj.subject_id);
        setSaving(false);
        setStep(4);
        return;
      }
      router.push(typeof dest === "function" ? dest(subj.subject_id) : (dest ?? next));
    } catch (e) {
      setError(e instanceof Error ? e.message : "저장 실패");
      setSaving(false);
    }
  }

  if (!loaded) return <p className="text-sm text-gray-500">불러오는 중…</p>;
  if (saving) return <p className="text-sm text-gray-500">저장 중…</p>;

  // 0 — 사주입력(별명+생년월일시)
  if (step === 0) {
    return (
      <StepShell step={0} total={total} title="사주 입력" desc="별명과 생년월일시·출생지를 입력하세요.">
        {mode !== "oneoff" && (
          <RelationSelect
            value={draft.relation}
            onChange={(v) => setDraft((d) => ({ ...d, relation: v }))}
          />
        )}
        <StepBirth
          initialProfile={draft.profile ?? undefined}
          initialNickname={draft.nickname}
          chooseNext={mode === "add"}
          // 선택 입력(혼인 상태·직업) — 물상해석(step 2)과 같은 draft.extended 를 쓴다.
          extended={draft.extended}
          onExtendedChange={(v) => setDraft((d) => ({ ...d, extended: v }))}
          onNext={(profile, nickname, action) => {
            const d = { ...draft, profile, nickname };
            setDraft(d);
            if (mode === "oneoff") finish(d);
            // add 바로가기: 만세력/테마사주/AI채팅은 즉시 저장 후 해당 화면으로 이동.
            // 만세력은 게이트웨이(사주 재선택)를 거치지 않고 그 사주의 결과 페이지로 직행한다.
            else if (mode === "add" && action === "manse")
              finish(d, (id) => `/manse/result?subject=${id}`);
            else if (mode === "add" && action === "theme") finish(d, "/themes");
            else if (mode === "add" && action === "chat") finish(d, "/chat");
            // calibrate(또는 edit의 "다음"): 용신확정부터 이어서 진행.
            else setStep(1);
          }}
        />
        {error && <p className="text-sm text-red-500">{error}</p>}
      </StepShell>
    );
  }

  // 1 — 용신확정(스킵 가능)
  if (step === 1 && draft.profile) {
    return (
      <StepShell
        step={1}
        total={total}
        title="용신 확정"
        desc="과거 경험으로 용신을 확정하면 풀이가 정확해져요. 건너뛰면 유력 후보를 사용합니다."
        canSkip
        onSkip={() => setStep(2)}
        onBack={() => setStep(0)}
      >
        <StepYongsin
          profile={draft.profile}
          initialYongsin={draft.yongsin}
          initialConfirmed={draft.yongsinConfirmed}
          onYongsin={(element, confirmed) =>
            setDraft((d) => ({ ...d, yongsin: element, yongsinConfirmed: confirmed }))
          }
        />
        <button
          onClick={() => setStep(2)}
          className="mt-2 w-full rounded bg-gray-900 py-2 text-sm text-white"
        >
          다음
        </button>
      </StepShell>
    );
  }

  // 2 — 물상해석(스킵 가능)
  if (step === 2) {
    return (
      <StepShell
        step={2}
        total={total}
        title="물상 해석"
        desc="직업·거주·혼인 정보(선택). 입력하면 발현 형태·택일 정밀도가 올라갑니다."
        canSkip
        onSkip={() => setStep(3)}
        onBack={() => setStep(1)}
      >
        <StepMulsang value={draft.extended} onChange={(v) => setDraft((d) => ({ ...d, extended: v }))} />
        <button
          onClick={() => setStep(3)}
          className="mt-2 w-full rounded bg-gray-900 py-2 text-sm text-white"
        >
          다음
        </button>
      </StepShell>
    );
  }

  // 4 — 현실 신호 캘리브레이션(신규 등록 완료 후, 스킵 가능) — 저장된 새 subject 기준.
  if (step === 4 && createdSubjectId) {
    return (
      <StepShell
        step={4}
        total={total}
        title="현실 신호 캘리브레이션"
        desc="과거에 실제 있었던 일을 알려주면 이 사주에 맞춰 풀이 정확도가 올라갑니다. 건너뛰어도 됩니다."
        canSkip
        onSkip={() => router.push(next)}
      >
        <StepRealityCalibration subjectId={createdSubjectId} onDone={() => router.push(next)} />
      </StepShell>
    );
  }

  // 3 — 페르소나(스킵 가능, 계정 전역)
  return (
    <StepShell
      step={3}
      total={total}
      title="페르소나 설정"
      desc="상담가 말투·난이도(계정 전체 공통). 건너뛰면 기본값으로 저장됩니다."
      canSkip
      onSkip={() => finish(draft)}
      onBack={() => setStep(2)}
    >
      <StepPersona value={draft.persona} onChange={(v) => setDraft((d) => ({ ...d, persona: v }))} />
      <button
        onClick={() => finish(draft)}
        className="mt-2 w-full rounded bg-gray-900 py-2 text-sm text-white"
      >
        완료
      </button>
      {error && <p className="text-sm text-red-500">{error}</p>}
    </StepShell>
  );
}

// 나와의 관계 선택(2026-10-14) — 첫 사주면 '본인', 가족·지인 사주는 해당 관계. 미설정도 허용(카드에서 나중에 설정).
function RelationSelect({ value, onChange }: { value: string | null; onChange: (v: string | null) => void }) {
  return (
    <label className="mb-3 block text-sm">
      <span className="text-gray-700">나와의 관계</span>
      <select
        value={value ?? ""}
        onChange={(e) => onChange(e.target.value === "" ? null : e.target.value)}
        className="mt-1 w-full rounded border px-2 py-1.5 text-sm"
      >
        <option value="">미설정 (나중에 사주목록에서 설정)</option>
        {RELATION_OPTIONS.map((o) => (
          <option key={o.key} value={o.key}>
            {o.label}
          </option>
        ))}
      </select>
      <span className="mt-1 block text-xs text-gray-400">
        본인은 계정에 한 명이에요. 채팅에서 &ldquo;남편은&rdquo;처럼 부르면 이 설정으로 찾아요.
      </span>
    </label>
  );
}
