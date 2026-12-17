import type { ReactNode } from "react";

export type Mood = "idle" | "nod" | "stop" | "sleep" | "look" | "proud";

const INK = "#1b1238", GLASS = "#8ff0ee", GLOVE = "#ff7eb6";
const eye = (x: number, h = 22) => <rect x={x - 7} y={62 - h / 2} width="14" height={h} rx="7" fill={GLASS} stroke="none" />;
const line = (d: string, w = 5, c = GLASS) => <path d={d} fill="none" stroke={c} strokeWidth={w} />;

const FACE: Record<Mood, ReactNode> = {
  idle: <><g className="dhaal__eyes">{eye(56)}{eye(94)}</g>{line("M69 73q6 5 12 0", 4)}</>,
  nod: <>{line("M47 66q9 -14 18 0")}{line("M85 66q9 -14 18 0")}{line("M66 72q9 9 18 0", 4)}</>,
  stop: <><rect x="28" y="40" width="94" height="44" rx="14" fill="#7d1730" stroke="none" />{line("M46 52l18 8", 5, "#ffb3c0")}{line("M104 52l-18 8", 5, "#ffb3c0")}<circle cx="57" cy="67" r="6" fill="#ffb3c0" stroke="none" /><circle cx="93" cy="67" r="6" fill="#ffb3c0" stroke="none" /></>,
  sleep: <>{line("M47 63h18", 5, "#5d8f9c")}{line("M85 63h18", 5, "#5d8f9c")}</>,
  look: <>{eye(56, 14)}<circle cx="96" cy="62" r="13" fill="none" stroke={GLASS} strokeWidth="4" /><circle cx="96" cy="62" r="5" fill={GLASS} stroke="none" /><path className="dhaal__scan" d="M34 46v32" stroke={GLASS} strokeWidth="3" opacity=".7" /></>,
  proud: <>{line("M47 66q9 -14 18 0")}{line("M85 66q9 -14 18 0")}<path d="M64 70q11 14 22 0z" fill={GLASS} stroke="none" /></>,
};
const HAND: Partial<Record<Mood, ReactNode>> = {
  nod: <path d="M134 104c-2 -8 0 -14 4 -20 3 -5 9 -3 9 3l-1 9h11c5 0 7 4 6 8l-4 15c-1 4 -4 6 -8 6h-11c-4 0 -5 -3 -5 -6z" fill={GLOVE} />,
  stop: <path d="M131 92c-5 -6 -1 -11 4 -8l5 4v-22c0 -6 8 -6 8 0v-5c0 -6 8 -6 8 0v5c0 -5 8 -5 8 1v6c0 -5 7 -5 7 1v22c0 13 -7 20 -18 20 -9 0 -13 -4 -22 -24z" fill={GLOVE} />,
  look: <g><path d="M146 92l14 22" strokeWidth="9" /><path d="M146 92l14 22" stroke="#f2495c" strokeWidth="4" /><circle cx="138" cy="78" r="17" fill={GLASS} /><path d="M128 72a12 12 0 0 1 8 -6" fill="none" stroke="#fff" strokeWidth="4" /></g>,
  proud: <g><path d="M140 84l-7 34 11 -6 7 10 3 -34z" fill="#f2495c" /><path d="M152 84l7 34 -11 -6 -7 10 -3 -34z" fill="#f2495c" /><circle cx="146" cy="76" r="17" fill="#ffc02e" /><path d="M138 76l6 6 10 -12" fill="none" strokeWidth="4.5" /></g>,
};

/** Dhaal (ढाल, shield): the Masking Machine's face. Six moods; what they mean is always said in words too. */
export function Dhaal({ mood = "idle", size = 96 }: { mood?: Mood; size?: number }) {
  return (
    <svg key={mood} className={`dhaal dhaal--${mood}`} viewBox="0 0 178 132" width={size} height={(size * 132) / 178} aria-hidden="true">
      <g stroke={INK} strokeWidth="4" strokeLinejoin="round" strokeLinecap="round">
        <path d={mood === "sleep" ? "M52 22q-14 -6 -20 4" : "M52 22v-8"} fill="none" /><circle cx={mood === "sleep" ? 30 : 52} cy={mood === "sleep" ? 28 : 9} r="7" fill="#f2495c" />
        <path d="M58 104h34v14h-34z" fill="#cfc9e2" /><path d="M42 128q2 -14 18 -14h30q16 0 18 14z" fill="#4a3a8c" />
        <rect x="7" y="48" width="16" height="32" rx="6" fill="#19b5a5" /><rect x="127" y="48" width="16" height="32" rx="6" fill="#19b5a5" />
        <rect x="18" y="26" width="114" height="80" rx="13" fill="#ffc02e" />
        <path d="M112 28h8a11 11 0 0 1 11 11v54a11 11 0 0 1 -11 11h-8z" fill="#d89322" stroke="none" />
        <path d="M12 22q0 -6 6 -6h114q6 0 6 6v8q0 4 -4 4h-118q-4 0 -4 -4z" fill="#19b5a5" /><path d="M22 21h60" stroke="#fff" strokeWidth="3" opacity=".6" />
        <rect x="28" y="40" width="94" height="44" rx="14" fill="#261a4d" />
        {FACE[mood]}
        <path d="M54 94v5M64 94v5M74 94v5M84 94v5M94 94v5" strokeWidth="3.4" />
        <path d="M75 8c-5 4 -10 5 -14 5 -1 13 3 21 14 27 11 -6 15 -14 14 -27 -4 0 -9 -1 -14 -5z" fill="#f2495c" /><path d="M69 23l5 5 9 -10" fill="none" stroke="#fff" strokeWidth="4" />
        <g className="dhaal__hand">{HAND[mood]}</g>
      </g>
      {mood === "sleep" && <g fill={INK} fontFamily="var(--display)" fontWeight="800"><text x="140" y="36" fontSize="24">z</text><text x="156" y="18" fontSize="18">z</text></g>}
    </svg>
  );
}

export function Says({ mood, size = 96, children, tone }: { mood: Mood; size?: number; children: ReactNode; tone?: "bad" }) {
  return (
    <div className="says" data-tone={tone}>
      <Dhaal mood={mood} size={size} />
      <div className="says__bubble">{children}</div>
    </div>
  );
}
