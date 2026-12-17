import type { Reidentification } from "../api";
import { Sheet } from "../toon/shapes";

const PLAIN: Record<string, string> = { dob_dt: "birth date", pincode: "PIN code", us_zip: "ZIP code", us_city: "city", us_state: "state" };
const plain = (c: string) => PLAIN[c.toLowerCase()] ?? c.replace(/_/g, " ").toLowerCase();
const list = (xs: string[]) => (xs.length < 2 ? xs.join("") : `${xs.slice(0, -1).join(", ")} and ${xs.at(-1)}`);

/** Where k sits on a dial from 1 (one person) to 100 or more, on a log scale. */
const angle = (k: number) => -90 + 180 * Math.min(1, Math.log10(Math.max(1, k)) / 2);
const point = (deg: number, r: number) => {
  const a = ((deg - 90) * Math.PI) / 180;
  return `${(110 + r * Math.cos(a)).toFixed(1)} ${(104 + r * Math.sin(a)).toFixed(1)}`;
};
const arc = (from: number, to: number) => `M${point(from, 84)} A84 84 0 0 1 ${point(to, 84)}`;

export default function RiskMeter({ risk }: { risk: Reidentification }) {
  const bad = risk.k < risk.min_k;
  const five = angle(5), twenty = angle(20);
  return (
    <Sheet className="risk" label="Could this still point at someone?">
      <h2>Could this still point at someone?</h2>
      <div className="risk__body">
        <svg viewBox="0 0 220 122" className="risk__dial" role="img" aria-label={`k is ${risk.k}. Below 5 is risky.`}>
          <path d={arc(-90, 90)} stroke="var(--ink)" strokeWidth="26" /><path d={arc(-90, five)} stroke="#f2495c" /><path d={arc(five, twenty)} stroke="#ffc02e" /><path d={arc(twenty, 90)} stroke="#19b5a5" />
          <text x={point(five, 100).split(" ")[0]} y={point(five, 100).split(" ")[1]} textAnchor="middle">5</text>
          <text x={point(twenty, 100).split(" ")[0]} y={point(twenty, 100).split(" ")[1]} textAnchor="middle">20</text>
          <g className="risk__needle" style={{ rotate: `${angle(risk.k)}deg` }}><path d="M110 104 C109 80 111 60 110 34" /><circle cx="110" cy="104" r="6" /></g>
        </svg>
        <p className="risk__k" data-bad={bad || undefined}><b>k = {risk.k}</b><span>{bad ? "Risky" : "Safe enough"}</span></p>
      </div>
      <p>{risk.k === 1 ? "At least one row fits exactly one customer" : `Every row fits at least ${risk.k} customers`} out of {risk.population.toLocaleString("en-IN")}, judging only by {list(risk.columns.map(plain))}.</p>
      {bad && <p>{risk.below} of {risk.rows} rows fit fewer than {risk.min_k} people. Leave out {risk.columns.length > 1 ? "one of those columns" : "that column"} and ask again.</p>}
    </Sheet>
  );
}
