"use client";

// [사주입력] 별명(비식별 라벨) + 생년월일시 + 출생지. BirthForm을 재사용하고 별명 입력을
// 폼 상단에 주입해 같은 제출로 처리한다. 별명은 2~10자(BasicProfile.display_name 규격).
// chooseNext(신규 등록 add 모드): "다음" 단일 버튼 대신 아래 순서의 영역을 제공한다(2026-11-30).
//   ① 선택 입력 — 현재 혼인 상태·하는 일(상태 칩 → 일하는 상태면 분야·한 줄 직무·고용형태까지,
//      설정 화면과 같은 입력 — 2단계 프로필의 일부, 건너뛰기 가능)
//   ② 바로 보기 — 만세력/테마사주/AI채팅 3버튼(같은 레벨). 즉시 저장 후 해당 화면으로 이동
//   ③ 캘리브레이션 — 짧은 설명 + 시작 버튼(용신확정→물상해석→페르소나→현실보정 진행)
//   ④ 안내 — 선택 입력·캘리브레이션은 설정 화면·사주목록에서 나중에 추가 입력 가능

import { useState } from "react";
import { BirthForm } from "@/components/manse/BirthForm";
import { MaritalField, OccupationField } from "@/components/onboarding/StepMulsang";
import type { ExtendedProfile, Profile } from "@/lib/types";

/** 신규 등록 사주입력 직후 선택지 — Wizard가 분기 처리한다. */
export type BirthNextAction = "manse" | "theme" | "chat" | "calibrate";

/** 바로 보기 3버튼 — 같은 레벨의 서비스 이동. 아이콘은 인라인 SVG(외부 아이콘 의존 없음). */
const SERVICES: { value: BirthNextAction; label: string; icon: React.ReactNode }[] = [
  {
    value: "manse",
    label: "만세력",
    // 네 기둥(연·월·일·시) 표
    icon: (
      <>
        <rect x="3.5" y="4.5" width="17" height="15" rx="2" />
        <path d="M3.5 9.5h17M7.75 4.5v15M12 4.5v15M16.25 4.5v15" />
      </>
    ),
  },
  {
    value: "theme",
    label: "테마사주",
    // 펼친 책
    icon: (
      <>
        <path d="M12 6.5C10.2 5.2 7.6 4.6 4 4.8v13.4c3.6-.2 6.2.4 8 1.7 1.8-1.3 4.4-1.9 8-1.7V4.8c-3.6-.2-6.2.4-8 1.7Z" />
        <path d="M12 6.5v13.4" />
      </>
    ),
  },
  {
    value: "chat",
    label: "AI 채팅상담",
    // 말풍선
    icon: (
      <>
        <path d="M4 6.5A2.5 2.5 0 0 1 6.5 4h11A2.5 2.5 0 0 1 20 6.5v7a2.5 2.5 0 0 1-2.5 2.5H11l-4.5 3.5V16A2.5 2.5 0 0 1 4 13.5v-7Z" />
        <path d="M8.5 10h.01M12 10h.01M15.5 10h.01" />
      </>
    ),
  },
];

function Icon({ children, className }: { children: React.ReactNode; className?: string }) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.6}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      className={className}
    >
      {children}
    </svg>
  );
}

interface Props {
  initialProfile?: Profile;
  initialNickname?: string;
  /** true면 선택 입력 + 바로 보기 3버튼 + 캘리브레이션 영역 — 신규 등록(add) 전용. */
  chooseNext?: boolean;
  /** 선택 입력(혼인 상태·하는 일) 값 — chooseNext 일 때만 쓴다. 저장은 Wizard가 한다. */
  extended?: ExtendedProfile;
  onExtendedChange?: (v: ExtendedProfile) => void;
  onNext: (profile: Profile, nickname: string, action?: BirthNextAction) => void;
}

export function StepBirth({
  initialProfile, initialNickname, chooseNext, extended, onExtendedChange, onNext,
}: Props) {
  const [nickname, setNickname] = useState(initialNickname ?? "");
  const [error, setError] = useState<string | null>(null);

  return (
    <BirthForm
      initial={initialProfile}
      heading={null}
      submitLabel="다음"
      onSubmit={(profile, action) => {
        const n = nickname.trim();
        if (n.length < 2 || n.length > 10) {
          setError("별명은 2~10자로 입력해 주세요.");
          return;
        }
        onNext(profile, n, action as BirthNextAction | undefined);
      }}
      actions={
        chooseNext
          ? (disabled) => (
              <div className="space-y-5">
                {/* ① 선택 입력 — 건너뛰어도 모든 기능을 쓸 수 있다(규칙 11). */}
                {onExtendedChange && (
                  <div className="space-y-4 rounded-lg border border-dashed border-gray-300 bg-gray-50 p-4 text-sm">
                    <div className="flex items-baseline justify-between gap-2">
                      <span className="font-semibold">선택 입력</span>
                      <span className="text-[11px] text-gray-400">건너뛰어도 돼요</span>
                    </div>
                    <MaritalField value={extended ?? {}} onChange={onExtendedChange} />
                    <OccupationField value={extended ?? {}} onChange={onExtendedChange} />
                    <p className="text-[11px] text-gray-400">
                      입력하면 테마사주와 AI 채팅상담에서 연애·결혼운과 직업운을 지금 상황에 맞춰
                      풀이해요. 직장인·사업 등 일하는 상태를 고르면 분야와 하는 일도 적을 수 있어요.
                    </p>
                  </div>
                )}

                {/* ② 바로 보기 — 같은 레벨 3버튼. 폭이 좁아도 3칸을 유지하고 아이콘을 위에 둔다. */}
                <div>
                  <span className="mb-2 block text-sm font-medium">바로 보기</span>
                  <div className="grid grid-cols-3 gap-2">
                    {SERVICES.map((s) => (
                      <button
                        key={s.value}
                        type="submit"
                        name="action"
                        value={s.value}
                        disabled={disabled}
                        className="flex flex-col items-center justify-center gap-1.5 rounded-lg bg-gray-900 px-1 py-3 text-white transition hover:bg-gray-700 disabled:bg-gray-400"
                      >
                        <Icon className="h-6 w-6">{s.icon}</Icon>
                        <span className="break-keep text-center text-xs font-medium leading-tight sm:text-sm">
                          {s.label}
                        </span>
                      </button>
                    ))}
                  </div>
                  <p className="mt-1.5 text-[11px] text-gray-400">
                    어느 것을 눌러도 사주는 저장돼요.
                  </p>
                </div>

                {/* ③ 캘리브레이션 — 설명 + 단계 이동 버튼(보조 버튼). */}
                <div className="space-y-2 rounded-lg border border-gray-200 p-4">
                  <p className="text-sm font-semibold">더 정확한 풀이를 원한다면</p>
                  <p className="text-xs leading-relaxed text-gray-500">
                    캘리브레이션은 용신 확정 → 물상 해석 → 상담 말투 → 현실 보정(과거에 실제 있었던 일
                    대조) 순서로 진행해요. 이 사주에 맞춰 풀이 정확도가 올라가고, 단계마다 건너뛸 수
                    있어요.
                  </p>
                  <button
                    type="submit"
                    name="action"
                    value="calibrate"
                    disabled={disabled}
                    className="flex w-full items-center justify-center gap-1.5 rounded-lg border border-gray-900 bg-white py-2 text-sm font-medium text-gray-900 transition hover:bg-gray-50 disabled:border-gray-300 disabled:text-gray-400"
                  >
                    <Icon className="h-4 w-4">
                      {/* 조절 슬라이더 */}
                      <path d="M4 7h9M17 7h3M4 12h3M11 12h9M4 17h11M19 17h1" />
                      <circle cx="15" cy="7" r="2" />
                      <circle cx="9" cy="12" r="2" />
                      <circle cx="17" cy="17" r="2" />
                    </Icon>
                    캘리브레이션 시작하기
                  </button>
                </div>

                {/* ④ 나중 입력 안내 */}
                <p className="text-[11px] leading-relaxed text-gray-400">
                  선택 입력과 캘리브레이션은 지금 하지 않아도 돼요. <b className="font-medium text-gray-500">설정</b>{" "}
                  화면이나 <b className="font-medium text-gray-500">사주목록</b>의 &lsquo;추가
                  정보·캘리브레이션&rsquo;에서 언제든 추가로 입력할 수 있어요.
                </p>
              </div>
            )
          : undefined
      }
    >
      <div>
        <span className="mb-1 block text-sm font-medium">별명</span>
        <input
          value={nickname}
          onChange={(e) => {
            setNickname(e.target.value);
            setError(null);
          }}
          placeholder="구분용 별명(예: 본인, 첫째, 신랑) 2~10자"
          className="w-full rounded border px-2 py-1 text-sm"
          maxLength={10}
        />
        {error && <p className="mt-1 text-xs text-red-500">{error}</p>}
        <p className="mt-1 text-[11px] text-gray-400">
          개인 식별 정보가 아닌, 목록에서 구분하기 위한 별명입니다.
        </p>
      </div>
    </BirthForm>
  );
}
