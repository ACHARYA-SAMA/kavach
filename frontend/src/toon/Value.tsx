import { memo, type ReactNode } from "react";
import type { Span } from "../api";

const KINDS: Record<string, string> = {
  CARD_NUMBER: "card number", CARD: "card number", AADHAAR: "Aadhaar number", PAN: "PAN", SSN: "SSN", ACCOUNT_NUMBER: "account number",
  ACCOUNT: "account number", PHONE: "phone number", PHONE_US: "phone number", EMAIL: "e-mail address", UPI_ID: "UPI handle",
  PERSON_NAME: "name", PINCODE: "PIN code", DOB: "birth date", ADDRESS: "address", MONEY: "amount", CREDIT_SCORE: "credit score",
  GENDER: "gender", CUSTOMER_ID: "customer key", IMMIGRATION: "visa status", CARD_EXPIRY: "card expiry", FREE_TEXT: "text", PII: "value",
  AGGREGATE: "total",
};
export const kindLabel = (k?: string | null) => (k && KINDS[k]) || "value";
const HIDDEN = /[X•]+/g;

/** Partial: the hidden characters sit under a strip of paint that still says XXXX, the allowed ones stay readable. */
function Painted({ text, kind }: { text: string; kind?: string | null }) {
  const parts: ReactNode[] = [];
  let at = 0;
  for (const m of text.matchAll(HIDDEN)) {
    if (m.index > at) parts.push(text.slice(at, m.index));
    parts.push(<i key={m.index} className="paint">{m[0]}</i>);
    at = m.index + m[0].length;
  }
  if (!at) return <>{text}</>;
  if (at < text.length) parts.push(text.slice(at));
  const seen = text.replace(HIDDEN, " ").replace(/[^\p{L}\p{N}@.]+/gu, " ").trim();
  return (
    <span className="masked">
      <span className="sr-only">{kindLabel(kind)}, partly hidden{seen ? `, shows ${seen}` : ""}</span>
      <span aria-hidden="true">{parts}</span>
    </span>
  );
}

/** One masked piece, drawn by what is left of it: a token is a ticket, [KIND] a black bar, a range a label. */
function Piece({ text, strategy, kind }: { text: string; strategy: string; kind?: string | null }) {
  if (text.startsWith("tok_")) return <span className="ticket"><span className="sr-only">{kindLabel(kind)}, hashed to token </span>{text}</span>;
  const label = /^\[([A-Z_ ]+)\]$/.exec(text);
  if (label) return <span className="redacted"><span className="sr-only">redacted </span>{kindLabel(label[1])}</span>;
  if (strategy === "GENERALIZE" && !/X/.test(text)) return <span className="range"><span className="sr-only">{kindLabel(kind)}, shown as range </span>{text}</span>;
  return <Painted text={text} kind={kind} />;
}

export const Value = memo(function Value({ value, strategy, spans, kind }: { value: unknown; strategy: string; spans?: Span[]; kind?: string | null }) {
  if (value === null || value === undefined) return <span className="nil">empty</span>;
  const text = String(value);
  if (/^<\d+ (rows|people)$|^1 person dominates$/.test(text)) {
    return <span className="too-few" title="Hidden: this total is about too few people">{text.replace("<", "fewer than ")}</span>;
  }
  if (strategy === "CLEAR") {
    // some numbers were already cut short in the bank's own records: don't let that pass for our masking
    return /^[Xx*]{4}[ -]?[Xx*]{4}/.test(text) ? <>{text} <span className="asis" title="The bank's own record holds it like this">stored like this</span></> : <>{text}</>;
  }
  if (strategy !== "SCRUB") return <Piece text={text} strategy={strategy} kind={kind} />;
  if (!spans?.length) return <>{text}</>;
  const parts: ReactNode[] = [];
  let at = 0;
  for (const [s, e, k, how] of spans) {
    if (s > at) parts.push(text.slice(at, s));
    parts.push(<Piece key={s} text={text.slice(s, e)} strategy={how} kind={k} />);
    at = e;
  }
  parts.push(text.slice(at));
  return <>{parts}</>;
});
