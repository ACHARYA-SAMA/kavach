import type { QueryResult, Step } from "../api";
import { Icon } from "../toon/bits";

const STEPS: { key: Step["step"]; name: string; does: string; icon: () => React.JSX.Element }[] = [
  { key: "parse", name: "Read", does: "Turn the SQL into a tree, in this database's own grammar", icon: Icon.eye },
  { key: "check", name: "Check", does: "One SELECT, bank tables only, no guessing at personal data", icon: Icon.shield },
  { key: "trace", name: "Trace", does: "Follow every output column back to the table it came from", icon: Icon.route },
  { key: "run", name: "Run", does: "Ask the database over a read-only connection", icon: Icon.store },
  { key: "mask", name: "Mask", does: "Cover what this badge and purpose don't allow, then check the exit", icon: Icon.brush },
];
const ms = (n: number) => (n < 0.1 ? "<0.1 ms" : `${n < 10 ? n.toFixed(1) : Math.round(n)} ms`);

/** The five stations every question goes through, with the time each one really took. */
export default function Pipeline({ result }: { result: QueryResult }) {
  const took = new Map(result.pipeline?.map((s) => [s.step, s.ms]));
  const stop = result.ok ? -1 : STEPS.findIndex((s) => s.key === result.stopped_at);
  return (
    <ol className="pipeline" aria-label="What happened to the question">
      {STEPS.map((s, i) => {
        const state = stop === -1 || i < stop ? "done" : i === stop ? "stopped" : "never";
        const t = took.get(s.key);
        return (
          <li key={s.key} data-state={state} title={s.does} style={{ ["--i" as string]: i }}>
            <span className="pipeline__gauge">{state === "stopped" ? <Icon.cross /> : <s.icon />}</span>
            <b>{s.name}</b>
            <span>{state === "stopped" ? "stopped" : state === "never" ? "not reached" : t === undefined ? "passed" : ms(t)}</span>
          </li>
        );
      })}
    </ol>
  );
}
