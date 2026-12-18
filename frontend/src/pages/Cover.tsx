import { useCallback, useEffect, useState, type FormEvent } from "react";
import { api, ROLE_INFO, ROLES, type Meta, type Setup, type User } from "../api";
import machine from "../art/machine.svg";
import catalog from "../art/catalog.svg";
import proof from "../art/proof.svg";
import rules from "../art/rules.svg";
import { message } from "../desk";
import { Btn, Icon, Notice } from "../toon/bits";
import { Cloth, clothWanted } from "../toon/Cloth";
import { CodeBoxes, Countdown, Qr } from "../toon/Code";
import { Dhaal, type Mood } from "../toon/Dhaal";
import { Portrait } from "../toon/Portrait";
import { Wave } from "../toon/shapes";
import { Value } from "../toon/Value";

const CARD: Record<string, [string, string]> = { Admin: ["4111 1111 1954 1924", "CLEAR"], Support: ["4111-XXXX-XXXX-1924", "PARTIAL"], Analyst: ["tok_9f2c41d07b6e", "HASH"] };
const STEPS = [
  { icon: Icon.eye, name: "Read", does: "Your SQL becomes a tree, in that database's own grammar." },
  { icon: Icon.shield, name: "Check", does: "One SELECT, the bank's tables only, and no guessing games." },
  { icon: Icon.route, name: "Trace", does: "Every output column is followed back to where it's stored." },
  { icon: Icon.store, name: "Run", does: "The database answers over a read-only connection." },
  { icon: Icon.brush, name: "Mask", does: "Values are covered for your badge, then checked at the exit." },
];
const FOUND = [
  { art: catalog, n: "6,881", what: "full card numbers in a column whose header says “reference”. The scanner read the values, not the label." },
  { art: rules, n: "3", what: "databases, one set of rules. SQLite, PostgreSQL and MySQL give the same masked answer, and a button proves it." },
  { art: proof, n: "1,29,260", what: "stored rows, fingerprinted. Attack them as much as you like and check the seals again." },
];

/* ---------------------------------------------------------------- the print on the cloth */
const INK = "#1b1238";
const PRINT = ["4111-XXXX-XXXX-1924", "+91-XXXXXX1099", "XXXXXX000G", "tok_9f2c41d07b6e", "XXXX XXXX 9946", "1982-XX-XX", "₹50K–1L", "122XXX", "[PHONE]", "tok_47b1e0c93a5d"];

async function printMask(ctx: CanvasRenderingContext2D, w: number, h: number) {
  await Promise.all([["800 120px \"Baloo 2 Variable\"", "Kavach कवच"], ["600 18px \"Spline Sans Mono\"", "X"], ["700 20px \"Figtree Variable\"", "A"]]
    .map(([f, t]) => document.fonts.load(f, t).catch(() => undefined)));
  ctx.fillStyle = "#ff9ccb";
  ctx.fillRect(0, 0, w, h);
  // the fabric's print: rows of masked values, like the inside of a bank envelope
  ctx.save();
  ctx.translate(w / 2, h / 2);
  ctx.rotate(-0.17);
  ctx.font = "600 17px \"Spline Sans Mono\"";
  ctx.fillStyle = "rgba(27, 18, 56, 0.15)";
  let n = 0;
  for (let y = -h; y < h; y += 36) {
    for (let x = -w - ((y / 36) % 2 ? 0 : 140); x < w;) {
      const t = PRINT[n++ % PRINT.length];
      ctx.fillText(t, x, y);
      x += ctx.measureText(t).width + 40;
    }
  }
  ctx.restore();
  // three ribbons, one per badge, running off the bottom
  const ribbons: [string, number][] = [["#4f86ff", 0.18], ["#ff8f2e", 0.5], ["#ff7eb6", 0.82]];
  for (const [colour, at] of ribbons) {
    for (const [stroke, width] of [[INK, 40], [colour, 30]] as const) {
      ctx.beginPath();
      ctx.moveTo(w * at - 60, h + 30);
      ctx.bezierCurveTo(w * at - 20, h * 0.86, w * at + 140, h * 0.9, w * at + 220, h * 0.78);
      ctx.strokeStyle = stroke;
      ctx.lineWidth = width;
      ctx.lineCap = "round";
      ctx.stroke();
    }
  }
  // the wordmark, in the same thick ink as the front page
  const big = Math.min(w * 0.17, h * 0.27, 230), cx = w / 2, cy = h * 0.47;
  ctx.textAlign = "center";
  ctx.lineJoin = "round";
  ctx.font = `800 ${big * 0.34}px "Baloo 2 Variable"`;
  ctx.fillStyle = INK;
  ctx.fillText("कवच", cx, cy - big * 0.86);
  ctx.font = `800 ${big}px "Baloo 2 Variable"`;
  ctx.lineWidth = big * 0.11;
  ctx.strokeStyle = INK;
  ctx.strokeText("Kavach", cx, cy + big * 0.06);
  ctx.fillText("Kavach", cx, cy + big * 0.06);
  ctx.strokeText("Kavach", cx, cy);
  ctx.fillStyle = "#fff";
  ctx.fillText("Kavach", cx, cy);
  // a sticker that says what to do
  const label = "Grab the cloth and pull", fs = Math.max(20, Math.min(34, w * 0.026));
  ctx.font = `800 ${fs}px "Baloo 2 Variable"`;
  const sw = ctx.measureText(label).width + fs * 1.6, sh = fs * 2;
  ctx.save();
  ctx.translate(cx, cy + big * 0.48);
  ctx.rotate(-0.05);
  for (const [dx, dy, fill] of [[0, 7, INK], [0, 0, "#ffc02e"]] as const) {
    ctx.beginPath();
    ctx.roundRect(-sw / 2 + dx, -sh / 2 + dy, sw, sh, 16);
    ctx.fillStyle = fill;
    ctx.fill();
    ctx.lineWidth = 3.5;
    ctx.stroke();
  }
  ctx.fillStyle = INK;
  ctx.textBaseline = "middle";
  ctx.fillText(label, 0, 2);
  ctx.restore();
  ctx.textBaseline = "alphabetic";
  ctx.font = `700 ${Math.max(15, fs * 0.62)}px "Figtree Variable"`;
  ctx.fillStyle = INK;
  ctx.fillText("Everything here starts masked. Your badge is underneath.", cx, cy + big * 0.48 + sh + 10);
  // a dotted tear line, though it tears anywhere
  ctx.setLineDash([14, 12]);
  ctx.lineWidth = 3;
  ctx.beginPath();
  ctx.moveTo(24, h * 0.72);
  ctx.lineTo(w - 24, h * 0.72);
  ctx.stroke();
  ctx.setLineDash([]);
  ctx.font = "28px \"Segoe UI Symbol\", \"Noto Sans Symbols 2\", sans-serif";
  ctx.textAlign = "left";
  ctx.fillText("✂", 30, h * 0.72 - 12);
}

/* ---------------------------------------------------------------- the desk: sign in with an authenticator */
type Step = "code" | "setup" | "scan";
const calm = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
const pause = (ms: number) => new Promise((r) => setTimeout(r, calm() ? 0 : ms));

function Desk({ meta, onSignedIn, onTour }: { meta: Meta; onSignedIn: (u: User) => void; onTour?: () => void }) {
  const [step, setStep] = useState<Step>("code");
  const [username, setUsername] = useState(() => localStorage.getItem("kavach.user") ?? "");
  const [code, setCode] = useState("");
  const [setupCode, setSetupCode] = useState("");
  const [setup, setSetup] = useState<Setup | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [state, setState] = useState<"wrong" | "right">();

  const go = (s: Step) => { setStep(s); setError(null); setCode(""); setState(undefined); };
  const send = async () => {
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      if (step === "setup") {
        setSetup(await api.setup(username.trim(), setupCode.trim()));
        go("scan");
      } else {
        const user = step === "scan" ? await api.confirm(username.trim(), code, setupCode.trim()) : await api.signIn(username.trim(), code);
        setState("right");
        await pause(700);
        onSignedIn(user);
      }
    } catch (e) {
      setError(message(e));
      setState("wrong");
      setCode("");
      setTimeout(() => setState(undefined), 600);
    } finally {
      setBusy(false);
    }
  };
  const submit = (e: FormEvent) => { e.preventDefault(); void send(); };
  useEffect(() => { if (code.length === 6 && step !== "setup" && username.trim()) void send(); }, [code]);   // eslint-disable-line react-hooks/exhaustive-deps

  const mood: Mood = state === "right" ? "proud" : state === "wrong" ? "stop" : busy ? "look" : code ? "nod" : "idle";
  const say = {
    code: ["Show your badge", "Your username and the six digits your authenticator app shows right now."],
    setup: ["Set up an authenticator", meta.demo ? "Demo mode: no setup code needed." : "You need the one-time setup code an Admin gave you."],
    scan: ["Scan this with your phone", "Then type the six digits it shows, to prove it worked."],
  }[step];
  return (
    <form className="desk" onSubmit={submit} data-step={step}>
      <div className="desk__head">
        <Dhaal mood={mood} size={92} />
        <div><h2>{say[0]}</h2><p>{say[1]}</p></div>
      </div>
      {step !== "scan" && (
        <label className="field"><span>Username</span>
          <input className="input" name="username" autoComplete="username" spellCheck={false} placeholder="admin_anita" value={username} onChange={(e) => setUsername(e.target.value)} />
        </label>
      )}
      {step === "setup" && !meta.demo && (
        <label className="field"><span>Setup code</span>
          <input className="input input--mono" autoComplete="off" spellCheck={false} placeholder="XXXX-XXXX-XXXX" value={setupCode} onChange={(e) => setSetupCode(e.target.value.toUpperCase())} />
        </label>
      )}
      {step === "scan" && setup && (
        <div className="desk__scan">
          <Qr rows={setup.qr} label={`QR code that adds ${setup.username} to an authenticator app`} />
          <ol className="desk__steps">
            <li>Open Google Authenticator, Microsoft Authenticator or any app that shows six-digit codes.</li>
            <li>Add an account and scan the code.</li>
            <li>Type the six digits it shows.</li>
          </ol>
          <details className="desk__key">
            <summary>Can't scan? Type a key instead</summary>
            <code>{setup.secret.match(/.{1,4}/g)?.join(" ")}</code>
            <a href={setup.link}>Open in an authenticator on this device</a>
          </details>
        </div>
      )}
      {step !== "setup" && (
        <div className="field"><span>Code from your authenticator</span>
          <span className="desk__code"><CodeBoxes value={code} onChange={setCode} state={state} autoFocus={step === "scan"} /><Countdown /></span>
        </div>
      )}
      {error && <Notice level="block" title={step === "setup" ? "Can't set that up" : "Not signed in"}>{error}</Notice>}
      {step === "code" && !meta.anyone_enrolled && (
        <Notice level="info" title="Nobody can sign in yet">Someone with access to the server runs <code>kavach enroll &lt;username&gt;</code> and hands you the one-time setup code it prints.</Notice>
      )}
      <div className="desk__go">
        <Btn type="submit" look="sun" disabled={busy || !username.trim() || (step !== "setup" && code.length < 6)}>
          {busy ? "Checking" : step === "code" ? "Sign in" : step === "setup" ? "Show my QR code" : "Turn it on and sign in"}
        </Btn>
        {step === "code"
          ? <button type="button" className="desk__link" onClick={() => go("setup")}>First time here? Set up an authenticator</button>
          : <button type="button" className="desk__link" onClick={() => go("code")}>Back to sign in</button>}
      </div>
      {meta.demo && onTour && (
        <p className="desk__demo"><b>Judging the demo?</b> <a href="#badges">Wear a demo badge</a>, no code needed, or <button type="button" className="desk__link" onClick={onTour}>take the 90-second tour</button>.</p>
      )}
    </form>
  );
}

/* ---------------------------------------------------------------- the front door */
let unveiled = false;     // the cloth hangs once per page load, not every time someone signs out

export default function Cover({ meta, users, error, onPick, onSignedIn }: {
  meta: Meta; users: User[]; error: string | null; onPick: (u: User, tour?: boolean) => void; onSignedIn: (u: User) => void;
}) {
  const [cloth, setCloth] = useState(() => !unveiled && clothWanted());
  const [falling, setFalling] = useState(false);
  const gone = useCallback(() => { unveiled = true; setCloth(false); }, []);
  useEffect(() => {
    if (!cloth) return;
    const root = document.documentElement;
    root.classList.add("hung");
    const key = (e: KeyboardEvent) => { if (!["Shift", "Control", "Alt", "Meta"].includes(e.key)) setFalling(true); };
    addEventListener("keydown", key);
    return () => { root.classList.remove("hung"); removeEventListener("keydown", key); };
  }, [cloth]);

  const crew = ROLES.map((r) => users.find((u) => u.role === r)).filter((u): u is User => !!u);
  const others = users.filter((u) => !crew.includes(u));
  const tour = meta.demo && crew.length ? () => onPick(crew[0], true) : undefined;
  return (
    <main className="front" data-unveiled={!cloth || undefined}>
      {cloth && (
        <Cloth print={printMask} onGone={gone} falling={falling}>
          <div className="cloth__ui">
            <Btn look="sun" onClick={() => setFalling(true)}>Let it drop</Btn>
            <span>or grab it anywhere and pull</span>
          </div>
        </Cloth>
      )}
      <section className="hero door">
        <header className="hero__bar"><span className="brand"><Dhaal size={56} /><span lang="hi">कवच</span></span><span>ZENITH '26, BFSI-01</span></header>
        <div className="hero__in">
          <div className="hero__text">
            <h1>Kavach</h1>
            <p className="hero__line">One question. Three&nbsp;badges. Three&nbsp;different&nbsp;answers.</p>
            {error && <Notice level="block" title="Can't sign you in">{error}</Notice>}
            <Desk meta={meta} onSignedIn={onSignedIn} onTour={tour} />
          </div>
          <img className="hero__art" src={machine} width="920" height="760" alt="Dhaal, a giant robot. Cards ride in on a belt, a huge marker covers the private parts, and three pipes send out three versions to three people. A burglar watches the belt." />
        </div>
      </section>
      <Wave above="var(--rani)" below={meta.demo ? "var(--sun)" : "#fff"} />

      {meta.demo && crew.length > 0 && (
        <section className="pick" id="badges">
          <svg className="ribbons" viewBox="0 0 1200 170" preserveAspectRatio="none" aria-hidden="true">
            {[["#4f86ff", "M760 -30C760 70 200 40 200 175"], ["#ff8f2e", "M830 -30C830 90 600 50 600 175"], ["#ff7eb6", "M900 -30C900 80 1000 60 1000 175"]].map(([c, d]) => (
              <g key={c} fill="none" vectorEffect="non-scaling-stroke"><path d={d} stroke="#1b1238" strokeWidth="34" vectorEffect="non-scaling-stroke" /><path d={d} stroke={c} strokeWidth="27" vectorEffect="non-scaling-stroke" /><path className="ribbons__flow" d={d} stroke="#fff" strokeWidth="5" vectorEffect="non-scaling-stroke" /></g>
            ))}
          </svg>
          <h2 className="pick__title">Demo badges</h2>
          <p className="pick__lead">Demo mode is on, so these work without a code. The data is synthetic, and the server still decides what each badge may see.</p>
          <div className="pick__cards">
            {crew.map((u, i) => {
              const [value, how] = CARD[u.role];
              return (
                <button key={u.username} type="button" className="badge" data-role={u.role} style={{ ["--i" as string]: i }} onClick={() => onPick(u)}>
                  <span className="badge__slot" aria-hidden="true" />
                  <Portrait user={u} size={112} />
                  <span className="badge__name">{u.display_name}</span>
                  <span className="badge__role">{u.role}</span>
                  <span className="badge__sees">{ROLE_INFO[u.role].sees}</span>
                  <span className="badge__value"><Value value={value} strategy={how} kind="CARD_NUMBER" /></span>
                  <span className="badge__go">Wear this badge</span>
                </button>
              );
            })}
          </div>
          <div className="pick__more">
            <details><summary>Six more people work here</summary><div>{others.map((u) => <Btn key={u.username} onClick={() => onPick(u)}><Portrait user={u} size={30} />{u.display_name}, {u.role}</Btn>)}</div></details>
          </div>
        </section>
      )}
      {meta.demo && crew.length > 0 && <Wave above="var(--sun)" below="#fff" />}

      <section className="how">
        <h2>What happens to your question</h2>
        <ol className="how__pipe">
          {STEPS.map((s, i) => <li key={s.name} style={{ ["--i" as string]: i }}><span className="how__gauge"><s.icon /></span><h3>{s.name}</h3><p>{s.does}</p></li>)}
        </ol>
      </section>
      <Wave above="#fff" below="var(--peacock)" />

      <section className="found">
        <h2>Already at work on Saffron Bank</h2>
        <ul>{FOUND.map((f, i) => <li key={f.n} style={{ ["--i" as string]: i }}><img src={f.art} alt="" width="260" height="210" /><b>{f.n}</b><p>{f.what}</p></li>)}</ul>
        {tour && <Btn look="sun" onClick={tour}><Icon.play /> Show me in 90 seconds</Btn>}
      </section>
    </main>
  );
}
