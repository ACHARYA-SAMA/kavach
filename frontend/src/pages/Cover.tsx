import { ROLE_INFO, ROLES, type User } from "../api";
import machine from "../art/machine.svg";
import catalog from "../art/catalog.svg";
import proof from "../art/proof.svg";
import rules from "../art/rules.svg";
import { Btn, Icon, Notice } from "../toon/bits";
import { Dhaal } from "../toon/Dhaal";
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

/** The front door. The machine is the whole idea: cards go in, three versions come out, one per badge. */
export default function Cover({ users, error, onPick }: { users: User[]; error: string | null; onPick: (u: User, tour?: boolean) => void }) {
  const crew = ROLES.map((r) => users.find((u) => u.role === r)!).filter(Boolean);
  const others = users.filter((u) => !crew.includes(u));
  return (
    <main className="front">
      <section className="hero">
        <header className="hero__bar"><span className="brand"><Dhaal size={56} /><span lang="hi">कवच</span></span><span>ZENITH '26, BFSI-01</span></header>
        <div className="hero__in">
          <div className="hero__text">
            <h1>Kavach</h1>
            <p className="hero__line">One question. Three&nbsp;badges. Three&nbsp;different&nbsp;answers.</p>
            <p className="hero__more">A bank's private data goes in. What comes out depends on who's asking, and the stored data never changes.</p>
            {error && <Notice level="block" title="Can't sign you in">{error}</Notice>}
            <div className="hero__go">
              <Btn look="sun" onClick={() => onPick(crew[0], true)}><Icon.play /> Take the 90-second tour</Btn>
              <a className="btn btn--plain" href="#badges">Pick a badge</a>
            </div>
          </div>
          <img className="hero__art" src={machine} width="920" height="760" alt="Dhaal, a giant robot. Cards ride in on a belt, a huge marker covers the private parts, and three pipes send out three versions to three people. A burglar watches the belt." />
        </div>
      </section>
      <Wave above="var(--rani)" below="transparent" />

      <section className="pick" id="badges">
        <svg className="ribbons" viewBox="0 0 1200 170" preserveAspectRatio="none" aria-hidden="true">
          {[["#4f86ff", "M760 -30C760 70 200 40 200 175"], ["#ff8f2e", "M830 -30C830 90 600 50 600 175"], ["#ff7eb6", "M900 -30C900 80 1000 60 1000 175"]].map(([c, d]) => (
            <g key={c} fill="none" vectorEffect="non-scaling-stroke"><path d={d} stroke="#1b1238" strokeWidth="34" vectorEffect="non-scaling-stroke" /><path d={d} stroke={c} strokeWidth="27" vectorEffect="non-scaling-stroke" /></g>
          ))}
        </svg>
        <div className="pick__cards">
          {crew.map((u) => {
            const [value, how] = CARD[u.role];
            return (
              <button key={u.username} type="button" className="badge" data-role={u.role} onClick={() => onPick(u)}>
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
          <p>These are the organisers' demo people, so there are no passwords. The server decides what each badge may see.</p>
          <details><summary>Six more people work here</summary><div>{others.map((u) => <Btn key={u.username} onClick={() => onPick(u)}><Portrait user={u} size={30} />{u.display_name}, {u.role}</Btn>)}</div></details>
        </div>
      </section>
      <Wave above="var(--sun)" below="#fff" />

      <section className="how">
        <h2>What happens to your question</h2>
        <ol className="how__pipe">
          {STEPS.map((s) => <li key={s.name}><span className="how__gauge"><s.icon /></span><h3>{s.name}</h3><p>{s.does}</p></li>)}
        </ol>
      </section>
      <Wave above="#fff" below="var(--peacock)" />

      <section className="found">
        <h2>Already at work on Saffron Bank</h2>
        <ul>{FOUND.map((f) => <li key={f.n}><img src={f.art} alt="" width="260" height="210" loading="lazy" /><b>{f.n}</b><p>{f.what}</p></li>)}</ul>
        <Btn look="sun" onClick={() => onPick(crew[0], true)}><Icon.play /> Show me in 90 seconds</Btn>
      </section>
    </main>
  );
}
