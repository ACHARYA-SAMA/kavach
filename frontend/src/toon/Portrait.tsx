import { useId, type ReactNode } from "react";
import type { Role, User } from "../api";

const INK = "#1b1238";
const HUE: Record<Role, string> = { Admin: "#4f86ff", Support: "#ff8f2e", Analyst: "#ff7eb6", Teller: "#2fc4b6", Manager: "#a78bfa" };
const SKIN = ["#8f5632", "#b87546", "#c98a5b", "#a4663d"];

interface Look { skin: string; behind?: ReactNode; hair: ReactNode; extra?: ReactNode; top?: ReactNode }

const LOOKS: Record<string, Look> = {
  admin_anita: {
    skin: "#a4663d",
    behind: <circle cx="62" cy="17" r="12" fill={INK} />,
    hair: <path d="M35 54C31 28 42 18 61 18S90 28 86 54c-3 -11 -8 -16 -14 -19 -11 7 -25 8 -37 19Z" fill={INK} />,
    top: <><path d="M47 86l14 18 14 -18 10 4 -8 30h-32l-8 -30z" fill="#fff" /><path d="M45 87l-9 9 8 8 -4 16M77 87l9 9 -8 8 4 16" fill="none" /><path d="M61 104v16" /></>,
    extra: <><circle cx="37" cy="67" r="3.6" fill="#ffc02e" /><circle cx="85" cy="67" r="3.6" fill="#ffc02e" /></>,
  },
  support_ravi: {
    skin: "#b87546",
    hair: <path d="M36 50C32 34 36 20 52 20c4 -7 30 -6 33 6 4 6 4 14 1 24 -2 -8 -5 -11 -9 -13 -12 3 -24 3 -32 -1 -4 3 -7 7 -9 14Z" fill={INK} />,
    top: <><path d="M48 86l13 12 13 -12" fill="none" /><path d="M61 98v22" fill="none" /><circle cx="66" cy="108" r="1.6" fill={INK} /></>,
    extra: <><path d="M35 56C33 20 89 20 87 56" fill="none" strokeWidth="5" /><rect x="29" y="50" width="11" height="19" rx="5" fill="#19b5a5" /><rect x="82" y="50" width="11" height="19" rx="5" fill="#19b5a5" /><path d="M35 69q2 12 16 11" fill="none" /><circle cx="53" cy="80" r="3.4" fill={INK} /></>,
  },
  analyst_kavya: {
    skin: "#c98a5b",
    behind: <path d="M33 92C24 60 28 18 61 18s37 42 28 74q-6 6 -14 2h-28q-8 4 -14 -2Z" fill="#3d1f4d" />,
    hair: <path d="M36 56C32 30 44 21 61 21s29 9 25 35c-2 -12 -9 -20 -25 -22 -16 2 -23 10 -25 22Z" fill="#3d1f4d" />,
    top: <path d="M47 86q14 14 28 0" fill="none" />,
    extra: <g fill="#fff" fillOpacity=".35" strokeWidth="3.2"><circle cx="50" cy="57" r="9" /><circle cx="72" cy="57" r="9" /><path d="M59 56q2 -2 4 0M41 55l-5 -2M81 55l5 -2" fill="none" /></g>,
  },
};
LOOKS.support = LOOKS.support_ravi;      // the desks on the staff file wear the cover people's drawings
LOOKS.analyst = LOOKS.analyst_kavya;

const HAIR = [
  <path d="M36 50C32 26 44 19 61 19s29 7 25 31c-3 -10 -7 -13 -12 -14H48c-5 1 -9 4 -12 14Z" fill={INK} />,
  <path d="M35 60C30 28 42 18 61 18s31 10 26 42c-2 -14 -6 -20 -14 -24 -12 6 -26 4 -38 24Z" fill="#4a2a1a" />,
  <path d="M36 48c0 -20 8 -29 25 -29s25 9 25 29c-5 -8 -14 -11 -25 -11s-20 3 -25 11Z" fill="#6b6480" />,
];

/** A hand-drawn bust. The three people on the cover have their own; everyone else is drawn from a small kit. */
export function Portrait({ user, size = 48, plain }: { user: User; size?: number; plain?: boolean }) {
  const clip = useId();
  const n = [...user.username].reduce((a, c) => a + c.charCodeAt(0), 0);
  const look: Look = LOOKS[user.username] ?? {
    skin: SKIN[n % SKIN.length], hair: HAIR[n % HAIR.length],
    behind: n % 2 ? <path d="M34 84C28 50 32 20 61 20s33 30 27 64Z" fill={n % 3 === 1 ? "#4a2a1a" : INK} /> : undefined,
    top: <path d="M47 86q14 12 28 0" fill="none" />,
  };
  return (
    <svg className="portrait" viewBox="0 0 122 122" width={size} height={size} aria-hidden="true">
      <clipPath id={clip}>{plain ? <path d="M0 0h122v122h-122z" /> : <path d="M3 0h116v61a58 58 0 0 1 -116 0z" />}</clipPath>
      {!plain && <circle cx="61" cy="61" r="58" fill={`color-mix(in srgb, ${HUE[user.role]} 34%, #fff)`} stroke={INK} strokeWidth="5" />}
      <g clipPath={`url(#${clip})`} stroke={INK} strokeWidth="4" strokeLinejoin="round" strokeLinecap="round">
        {look.behind}
        <path d="M14 126c1 -28 12 -38 32 -41h30c20 3 31 13 32 41z" fill={HUE[user.role]} />
        {look.top}
        <path d="M51 74h20v13q-10 10 -20 0z" fill={look.skin} />
        <circle cx="37" cy="59" r="6" fill={look.skin} /><circle cx="85" cy="59" r="6" fill={look.skin} />
        <path d="M38 46c0 -16 9 -22 23 -22s23 6 23 22v13c0 14 -11 23 -23 23s-23 -9 -23 -23z" fill={look.skin} />
        {look.hair}
        <path d="M45 49q4 -3 9 -1M68 48q5 -2 9 1" fill="none" strokeWidth="3.2" />
        <circle cx="50" cy="57" r="2.8" fill={INK} stroke="none" /><circle cx="72" cy="57" r="2.8" fill={INK} stroke="none" />
        <path d="M61 58l-2.500 8h4" fill="none" strokeWidth="2.6" /><path d="M54 72q7 5 14 0" fill="none" strokeWidth="3.4" />
        {look.extra}
      </g>
      {!plain && <circle cx="61" cy="61" r="58" fill="none" stroke={INK} strokeWidth="5" />}
    </svg>
  );
}
