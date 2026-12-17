import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { ROLES } from "./api";
import { useDesk, type PageId } from "./desk";
import { Btn } from "./toon/bits";
import { Dhaal, type Mood } from "./toon/Dhaal";

interface Stop { mood: Mood; say: ReactNode; secs: number; look?: string; go: (d: ReturnType<typeof useDesk>) => void | Promise<void> }
const as = (d: ReturnType<typeof useDesk>, role: (typeof ROLES)[number]) => d.users.find((u) => u.role === role)!;
const turn = (d: ReturnType<typeof useDesk>, p: PageId) => { if (d.page !== p) d.go(p); };

/* Ninety seconds, offline. Every stop presses the buttons a judge would press, so what you see is what really runs. */
const STOPS: Stop[] = [
  { mood: "idle", secs: 9, look: ".answersheet", say: <><b>I'm Dhaal. That's Hindi for shield.</b> This is Anita, an Admin, asking about customers. An Admin sees everything, PAN and Aadhaar numbers included.</>, go: (d) => { turn(d, "query"); return d.play("identity", "single", as(d, "Admin")); } },
  { mood: "nod", secs: 10, look: ".answersheet", say: <><b>Same question, Ravi's badge.</b> Support answers phones, so Ravi gets last digits and initials. The rest is masked on the way out. Nothing stored was touched.</>, go: (d) => { turn(d, "query"); return d.play("identity", "single", as(d, "Support")); } },
  { mood: "proud", secs: 10, look: ".comic", say: <><b>All three side by side.</b> Kavya is an Analyst, who can count and join people by hashed token and never learns who they are.</>, go: (d) => { turn(d, "query"); return d.play("identity", "compare", as(d, "Analyst")); } },
  { mood: "look", secs: 11, look: ".evidence", say: <><b>Nobody told me where the secrets were.</b> I read every column. The header here says "reference", but thousands of the values are real card numbers.</>, go: (d) => turn(d, "scanner") },
  { mood: "stop", secs: 10, look: ".stopped", say: <><b>Now someone gets sneaky.</b> They sort a made-up number in among real phones to home in on one. Blocked, and noted in the audit trail.</>, go: (d) => { turn(d, "query"); return d.play("sort-guess", "single", as(d, "Analyst")); } },
  { mood: "stop", secs: 11, look: ".answersheet", say: <><b>Sneakier: one applicant repeated 60 times to look like a crowd.</b> I count people, not rows, so the average stays hidden.</>, go: (d) => { turn(d, "query"); return d.play("one-person-average", "single", as(d, "Analyst")); } },
  { mood: "look", secs: 10, look: ".lineage", say: <><b>How do I know?</b> I follow every value from the table it lives in, through the query, to the rule. Renaming it doesn't help.</>, go: (d) => { turn(d, "query"); return d.play("function", "single", as(d, "Support")); } },
  { mood: "proud", secs: 11, look: ".seals", say: <><b>And the stored data?</b> Each table has a seal made from every row. All that poking around, and not one is broken.</>, go: (d) => turn(d, "integrity") },
  { mood: "nod", secs: 0, look: ".crew", say: <><b>Your turn.</b> Pick a badge, ask anything, and try to get a card number out of me.</>, go: (d) => { turn(d, "query"); return d.play("identity", "single", as(d, "Support")); } },
];

export default function Tour({ onClose }: { onClose: () => void }) {
  const d = useDesk();
  const desk = useRef(d);
  desk.current = d;
  const [at, setAt] = useState(0);
  const [paused, setPaused] = useState(() => matchMedia("(prefers-reduced-motion: reduce)").matches);
  const [ring, setRing] = useState<DOMRect | null>(null);
  const box = useRef<HTMLElement>(null);
  const stop = STOPS[at];
  const last = at === STOPS.length - 1;

  const point = useCallback((scroll: boolean) => {
    const el = stop.look ? document.querySelector(stop.look) : null;
    if (!el) return setRing(null);
    if (scroll) {
      const top = el.getBoundingClientRect().top + scrollY - 110;
      scrollTo({ top: Math.max(0, top), behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
    }
    setRing(el.getBoundingClientRect());
  }, [stop.look]);

  useEffect(() => {
    let live = true;
    void Promise.resolve(stop.go(desk.current)).then(() => { setTimeout(() => live && point(true), 350); });
    const follow = setInterval(() => live && point(false), 250);
    return () => { live = false; clearInterval(follow); };
  }, [at, stop, point]);
  useEffect(() => {
    if (paused || last) return;
    const t = setTimeout(() => setAt((x) => x + 1), stop.secs * 1000);
    return () => clearTimeout(t);
  }, [at, paused, last, stop.secs]);
  useEffect(() => { box.current?.focus(); }, []);

  return (
    <>
      {ring && <span className="tour__ring" aria-hidden="true" style={{ top: ring.top - 8, left: ring.left - 8, width: ring.width + 16, height: Math.min(ring.height, innerHeight) + 16 }} />}
      <aside ref={box} className="tour" tabIndex={-1} aria-label="Guided tour" onKeyDown={(e) => { if (e.key === "Escape") onClose(); }}>
        <Dhaal mood={stop.mood} size={150} />
        <div className="tour__bubble">
          <p aria-live="polite">{stop.say}</p>
          <div className="tour__foot">
            <span className="tour__dots" aria-label={`Stop ${at + 1} of ${STOPS.length}`} role="img">{STOPS.map((_, i) => <i key={i} data-on={i <= at || undefined} />)}</span>
            {at > 0 && <Btn look="quiet" onClick={() => setAt(at - 1)}>Back</Btn>}
            {!last && <Btn look="quiet" onClick={() => setPaused(!paused)}>{paused ? "Play" : "Pause"}</Btn>}
            {last ? <Btn look="ink" onClick={onClose}>Let me try</Btn> : <><Btn look="ink" onClick={() => setAt(at + 1)}>Next</Btn><Btn look="quiet" onClick={onClose}>Stop the tour</Btn></>}
          </div>
          {!last && !paused && <span key={at} className="tour__time" style={{ animationDuration: `${stop.secs}s` }} aria-hidden="true" />}
        </div>
      </aside>
    </>
  );
}
