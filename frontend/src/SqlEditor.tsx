import { useEffect, useRef } from "react";
import { EditorState } from "@codemirror/state";
import { EditorView, keymap, placeholder } from "@codemirror/view";
import { basicSetup } from "codemirror";
import { MySQL, PostgreSQL, sql, SQLite } from "@codemirror/lang-sql";
import { HighlightStyle, syntaxHighlighting } from "@codemirror/language";
import { tags } from "@lezer/highlight";

const DIALECTS = { sqlite: SQLite, postgres: PostgreSQL, mysql: MySQL };
const theme = EditorView.theme({
  "&": { fontSize: "15px", backgroundColor: "transparent" },
  ".cm-content": { fontFamily: "var(--mono)", padding: "12px 0", caretColor: "var(--role)", lineHeight: "24px" },
  ".cm-gutters": { backgroundColor: "transparent", border: "none", color: "var(--ink-3)" },
  ".cm-activeLine, .cm-activeLineGutter": { backgroundColor: "transparent" },
  "&.cm-focused": { outline: "3px solid var(--ink)", outlineOffset: "3px" },
  ".cm-selectionBackground, &.cm-focused .cm-selectionBackground": { backgroundColor: "color-mix(in srgb, var(--role) 20%, transparent) !important" },
  ".cm-tooltip": { border: "1.5px solid var(--ink)", background: "#fff", borderRadius: "6px" },
  ".cm-placeholder": { color: "var(--ink-3)" },
});
const pens = HighlightStyle.define([
  { tag: tags.keyword, color: "#1c2350", fontWeight: "600" },
  { tag: tags.string, color: "#8a3b00" },
  { tag: tags.number, color: "#0b6b58" },
  { tag: tags.comment, color: "#5d6587" },
]);

export default function SqlEditor({ value, onChange, onRun, dialect, schema }: {
  value: string; onChange: (v: string) => void; onRun: () => void; dialect: string; schema: Record<string, string[]>;
}) {
  const host = useRef<HTMLDivElement>(null);
  const view = useRef<EditorView | null>(null);
  const live = useRef({ onRun, onChange });
  live.current = { onRun, onChange };
  const tables = JSON.stringify(schema);

  useEffect(() => {
    const v = new EditorView({
      parent: host.current!,
      state: EditorState.create({
        doc: value,
        extensions: [
          keymap.of([{ key: "Mod-Enter", preventDefault: true, run: () => (live.current.onRun(), true) }]),
          basicSetup,
          syntaxHighlighting(pens),
          sql({ dialect: DIALECTS[dialect as keyof typeof DIALECTS] ?? SQLite, schema: JSON.parse(tables), upperCaseKeywords: true }),
          theme,
          placeholder("SELECT … FROM customers"),
          EditorView.lineWrapping,
          EditorView.updateListener.of((u) => {
            if (u.docChanged && u.transactions.some((t) => t.isUserEvent("input") || t.isUserEvent("delete") || t.isUserEvent("undo") || t.isUserEvent("redo") || t.isUserEvent("move"))) live.current.onChange(u.state.doc.toString());
          }),
          EditorView.contentAttributes.of({ "aria-label": "SQL question" }),
        ],
      }),
    });
    view.current = v;
    return () => v.destroy();
    // the document is kept in step below; only a new dialect or schema rebuilds the editor
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [dialect, tables]);

  useEffect(() => {
    const v = view.current;
    if (v && v.state.doc.toString() !== value) v.dispatch({ changes: { from: 0, to: v.state.doc.length, insert: value } });
  }, [value]);

  return <div ref={host} className="editor" />;
}
