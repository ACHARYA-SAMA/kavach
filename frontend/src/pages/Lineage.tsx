import { useState } from "react";
import { RULE_WORD, TAG_INFO, type QueryResult, type RoleView, type Tag } from "../api";
import { useDesk } from "../desk";
import { Btn, Icon } from "../toon/bits";
import { Pipe, Sheet } from "../toon/shapes";
import { Value } from "../toon/Value";

const SHOW = 5;

/** Stored column, what the query did to it, its new name, the rule, and what came out. One pipe per column. */
export default function Lineage({ result, view }: { result: QueryResult; view: RoleView }) {
  const { user } = useDesk();
  const [all, setAll] = useState(false);
  const cols = (view.columns ?? []).map((c, i) => ({ c, i })).sort((a, b) => Number(b.c.strategy !== "CLEAR") - Number(a.c.strategy !== "CLEAR"));
  const sample = (i: number) => Math.max(0, (view.rows ?? []).findIndex((r) => r[i] !== null && r[i] !== undefined));

  return (
    <Sheet className="lineage" label="How each column got here">
      <h2>How each column got here</h2>
      <p className="fine">Renaming a column doesn't fool Dhaal. Every value is followed from the table it's stored in, through your query, to the rule for {user.role}.</p>
      <ol>
        {(all ? cols : cols.slice(0, SHOW)).map(({ c, i }) => {
          const tag = c.tags[0] as Tag | undefined;
          const color = tag ? TAG_INFO[tag].color : "#8d86ad";
          const at = sample(i);
          return (
            <li key={i} style={{ ["--c" as string]: color }}>
              <span className="lineage__from">
                {c.sources.length === 0 && <span className="lineage__src">{c.reason.startsWith("lineage") ? "can't be traced" : "your own text"}</span>}
                {c.sources.slice(0, 3).map((s, n) => <span key={n} className="lineage__src"><small>{s.table}</small>{s.column}</span>)}
                {c.sources.length > 3 && <span className="fine">and {c.sources.length - 3} more</span>}
              </span>
              <Pipe color={color}>{c.steps.length > 0 ? c.steps.slice(0, 2).map((s) => s.replace(/_/g, " ")).join(", ") : "as stored"}</Pipe>
              <span className="lineage__name">{c.name}</span>
              <Pipe color={color}>{RULE_WORD[c.strategy]}</Pipe>
              <span className="lineage__out">
                <span><Value value={view.rows?.[at]?.[i]} strategy={c.strategy} spans={view.spans?.[`${at}:${i}`]} kind={c.kind} /></span>
                {c.reason && <small>{c.reason}</small>}
              </span>
            </li>
          );
        })}
      </ol>
      <div className="lineage__foot">
        {cols.length > SHOW && <Btn onClick={() => setAll(!all)}>{all ? "Show fewer" : `Show all ${cols.length} columns`}</Btn>}
        <details><summary><Icon.page /> The SQL that really ran</summary><pre>{result.executed_sql}</pre></details>
      </div>
    </Sheet>
  );
}
