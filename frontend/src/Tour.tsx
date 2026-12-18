import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { useDesk, type PageId } from "./desk";
import { Btn } from "./toon/bits";
import { Dhaal, type Mood } from "./toon/Dhaal";

type Desk = ReturnType<typeof useDesk>;
interface Stop { mood: Mood; say: ReactNode; secs: number; look?: string; go: (d: Desk) => void | Promise<void> }
const turn = (d: Desk, p: PageId) => { if (d.page !== p) d.go(p); };
const ask = (scenario: string, how: "single" | "compare") => (d: Desk) => { turn(d, "query"); return d.play(scenario, how); };

/* Ninety seconds, offline, with only the Admin signed in: Compare masks one real answer for every role, so nobody has to
   read out codes. Every stop presses the buttons a person would. */
const STOPS: Stop[] = [
  { mood: "idle", secs: 10, look: ".answersheet", say: <><b>I'm Dhaal. That's Hindi for shield.</b> This is what an Admin sees: names, PAN, Aadhaar, everything.</>, go: ask("identity", "single") },
  { mood: "proud", secs: 14, look: ".comic", say: <><b>Same customer, three badges.</b> Support gets last digits and initials, enough to help a caller. An Analyst gets hashed tokens and never learns who it is.</>, go: ask("identity", "compare") },
  { mood: "look", secs: 13, look: ".evidence", say: <><b>Nobody told me where the secrets were.</b> I read every column. This header says "reference", but thousands of its values are real card numbers.</>, go: (d) => turn(d, "scanner") },
  { mood: "stop", secs: 13, look: ".comic", say: <><b>Now someone gets sneaky.</b> They sort a made-up number in among real phones to home in on one. Support and the Analyst are both stopped.</>, go: ask("sort-guess", "compare") },
  { mood: "stop", secs: 13, look: ".comic", say: <><b>Sneakier: one applicant repeated 60 times to look like a crowd.</b> I count people, not rows, so the average stays hidden.</>, go: ask("one-person-average", "compare") },
  { mood: "look", secs: 12, look: ".lineage", say: <><b>How do I know?</b> I follow every value from the table it lives in, through the query, to the rule. Renaming it doesn't help.</>, go: ask("function", "single") },
  { mood: "proud", secs: 12, look: ".seals", say: <><b>And the stored data?</b> Each table has a seal made from every row. All that poking around, and not one is broken.</>, go: (d) => turn(d, "integrity") },
  { mood: "nod", secs: 0, look: ".menu", say: <><b>Your turn.</b> Pick a question, or write your own, and try to get a card number past me.</>, go: ask("identity", "compare") },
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
