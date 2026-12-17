import type { ReactNode } from "react";
import { Wave } from "./shapes";

/** The coloured top of a page: what it is for, and its picture. The colour is the badge being worn. */
export function Stage({ title, children, art, actions }: { title: string; children: ReactNode; art: string; actions?: ReactNode }) {
  return (
    <div className="stage">
      <div className="stage__in">
        <div className="stage__text"><h1>{title}</h1><p>{children}</p>{actions && <div className="stage__actions">{actions}</div>}</div>
        <img src={art} alt="" width="330" height="270" />
      </div>
      <Wave above="var(--hue)" below="var(--tint)" />
    </div>
  );
}
