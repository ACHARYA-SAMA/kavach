# Kavach: the pitch (4 speakers, 6 minutes)

Each speaker has about 90 seconds and one job. One laptop, and **whoever speaks, drives**.
Lines in *[brackets]* are what's on screen or what to click. Lines marked **CUT** go first if the slot is 5 minutes.

**The rule from round one: show the solution, don't retell the problem.** The problem gets 25 seconds. If a juror interrupts,
answer with something on screen.

| | Part | Time | Job | Suggested owner |
|---|---|---|---|---|
| **1** | The promise, and the first mask | 0:00 to 1:15 | Say what we built in one line, then show it | Best storyteller |
| **2** | How it finds and masks | 1:15 to 2:45 | The scanner and the databases, live | Calmest on the keyboard |
| **3** | Try to break it | 2:45 to 4:15 | Prove it can't be tricked by the obvious and the sneaky | Whoever knows the engine (lineage, exit check) |
| **4** | The insider, and the proof | 4:15 to 6:00 | The jury's question: the teller who uses it all day | Whoever knows sign-in (Reyhan) |

Three lines everyone must be able to say:
1. **We don't mask the database. We mask the answer.**
2. **It follows the value, not the column name.**
3. **It counts people, not rows.**

---

## Speaker 1: the promise, and the first mask (0:00 to 1:15)

*[A new browser tab on the front page, cloth hanging. Everyone is signed in on the tab next to it.]*

> Priya works a bank's support desk. A customer calls about a blocked card. She opens his record and sees everything: card
> number, PAN, Aadhaar, balance. She needed four digits.
>
> We built **Kavach**, Hindi for armour. *[tear the cloth, then close that tab: Arman's desk is next to it]* It sits between the bank's people and
> its databases. **We don't mask the database. We mask the answer**, for whoever is asking, at the moment they ask.

*[Ask page. Choose "One customer, every identifier", then press "Compare three badges".]*

> One question, three badges. The Admin sees the whole person. Support sees the last four digits and the initials: enough to
> help a caller. The Analyst sees tokens. The same customer always gets the same token, so counting still works, but the analyst
> never learns who it is.
>
> Nothing in the bank's tables changed. [Speaker 2], how did it know what to hide?

---

## Speaker 2: how it finds and masks (1:15 to 2:45)

*[Catalog page.]*

> Nobody told it. When it starts, the scanner reads every column's header **and a sample of its values**. It tagged 51 of 120
> columns in about two seconds, as `PII_HIGH`, `FINANCIAL_CONFIDENTIAL` and so on, and it can say why for each one.
>
> Look at this column. *[transactions.ref_no]* It's called "reference", so a header check would call it safe. Kavach looked
> inside and found card numbers: **6,881 of them** in the full table. Here's a PAN behind a column called `col_7`. And `pita_nm`:
> it reads Hinglish. That's a father's name.
>
> It uses rules, not an AI model, on purpose. Patterns, plus the Luhn check that real card numbers pass. An auditor can read every
> reason, and no customer data leaves the bank.

*[Rules page, two seconds only.]*

> Each tag and each role has a rule: partial, hashed, a range, or redacted. Change one, and the very next answer follows it.

*[Back to Ask, press "Check every database".]* **CUT** if short

> And one engine covers SQLite, PostgreSQL and MySQL. Same question, same masked answer, and a button that proves it.
>
> Masking is easy when people ask nicely. [Speaker 3] won't.

---

## Speaker 3: try to break it (2:45 to 4:15)

*[Ask page. Use Compare so Support and Analyst are both shown at once. Pick from "Try to break it".]*

> The obvious trick: if masking goes by column name, rename the column. Or wrap it in a function. *[choose "Hide a card inside a function"]*
>
> Redacted. Kavach doesn't check names, **it follows the value**. Every output column is traced back through aliases,
> sub-queries, CTEs, unions and functions to the table it came from. *[open "How each column got here"]* Here's the path.
> Anything computed from a protected column is redacted.

*[Choose "Sort a guess in among the phones".]*

> Sneakier: don't read the phone number, sort a guess in among the real ones and see where it lands. Blocked. Sorting and
> filtering by private data is stopped, because a hidden value can leak through *where* a row appears.

*[Choose "Average one person's income".]*

> Sneakiest: ask for an average, but make sure only one person is in the group, repeated 60 times to look like a crowd.
> Count rows and it looks safe: sixty. **We count people.** An average comes out only if at least 5
> different people stand behind it and nobody holds more than 60% of it. Hidden.
>
> *[Choose "Zero every balance".]* **CUT** if short. And writes? One SELECT only, and the connection is read-only in the
> database itself.
>
> And if all of that somehow failed, there is a **second lock at the exit**. Before any answer leaves, every clear cell is
> checked against the identifiers the bank really stores. If one would get out, the whole answer is held. It's built
> separately from the tracer on purpose: it assumes the tracer can be fooled.
>
> That's the clever attacker. But most people with access aren't clever. They're just trusted. [Speaker 4].

---

## Speaker 4: the insider, and the proof (4:15 to 6:00)

*[Switch to the Counter desk, the Teller. Run "One customer, every identifier".]*

> Last round we were asked the right question: what about the people who use the system all day? So meet the teller. She sees
> **only her own branch's customers**, partly masked. Another branch's customer doesn't exist for her: not in a search, not in a
> join, not in a total.

*[Click a masked PAN, "Ask to see", type "Customer at the counter needs the PAN corrected".]*

> Sometimes she really needs the full number. So she asks, for one field of one customer, with a reason.

*[Switch to the Branch manager, Access page, allow it. Switch back to the Teller, Access page, "Show it".]*

> Her branch manager allows it. She sees that one value, and it closes in 15 minutes. The manager can't approve their own request,
> and can't approve another branch's. **Two people, one value, one clock.**

*[Switch to Arman, Audit page.]*

> Every step is here: who, when, why. What's missing is the values. A privacy tool's own log shouldn't be the next leak.

*[Proof page, check the seals.]*

> And the promise that the data is never touched? Each of the nine tables has a seal made from every row. After everything we just
> did to it: not one broken.
>
> **419+ automated tests**, run against all three databases on every change. Twenty people asking at once for two minutes:
> **4,332 questions, no errors**, typically 40 milliseconds each. **CUT** if short
>
> Priya still helps her customer. The analyst still gets the report. And nobody sees more than their job needs.
>
> **We don't mask the database. We mask the answer.** That's Kavach. Now please, try to get a card number past it.

*All four step forward for questions.*

---

## Questions: who answers what

Answer in one or two sentences, then stop. If you don't know, say "good question, here's what we do know" and hand it on.
Being honest about limits scores better than bluffing.

| Question | Owner | Answer |
|---|---|---|
| Why not just database views or PostgreSQL's built-in masking? | 3 | Those work on one database and look at columns, not queries. A view can't see that a card number came out through a function or a sort. We export views too, as a second layer. |
| What stops a teller or a trusted employee leaking data? | 4 | They reach only their own branch, identifiers stay masked, and one full value takes a reason, a second person and a 15-minute clock. Everything is logged, and unusual use raises a score. Automatic lockouts and a name watermark are next. |
| Someone can still photograph the screen. | 4 | Yes. No software stops that. We make a leak small, rare and traceable: there is little on the screen worth photographing, and the log says who was looking. |
| Which model do you use for pattern recognition? | 2 | None. Regex, the Luhn check, header hints and name lists, combined into a confidence score. 0.60 or more is tagged, 0.35 to 0.60 goes to a person. |
| What if the scanner misses a column? | 2 | Columns it's unsure about stay masked until a person decides, and columns it has never seen count as `PII_HIGH`. If it wrongly clears one, the exit check still stops any card, PAN, Aadhaar or phone number the bank has stored, and an Admin can retag it. A name in such a column could get through. |
| Regex is old. Why not ML? | 2 | Every tag has to be explainable to an auditor: "the header says reference, but a share of the sampled values are valid card numbers". It gives the same answer every time and nothing leaves the bank. A small model running inside the bank would be a sensible addition for free text. |
| Can someone still work out a balance? | 3 | Yes, honestly: filtering by balance is allowed, so a patient user could bracket one. Every query is audited and each user has an oddness score, so it shows up. Totals are rounded to 3 figures. That's not differential privacy and we don't claim it is. |
| How does it scale to millions of rows? | 4 | The query runs inside the database; we only mask what comes back, capped at 500 rows. The scan samples values. 40 ms typical, 150 ms for the slowest 5%. |
| Is it compliant with DPDP / GDPR / HIPAA? | 1 | The Proof page has a report mapping every control to DPDP, RBI, PCI DSS, GDPR and HIPAA. It's a working aid, not a certificate. Purpose limitation from DPDP is built in: each question says why it's asked, and a purpose can only remove access. |
| What about production? | 4 | Put it behind the bank's SSO, give it a SELECT-only database account, add HTTPS, and make sure only Kavach holds that account, so nobody can go around it. We left HTTPS out on purpose for the hackathon. |
| Why does the Admin see everything? | 1 | The problem statement says so. In a real bank that role would be tiny, and every Admin query is audited too. |
| What if the manager and the teller work together? | 4 | Then both names are on the request, with the reason, the time and the record. It's one value at a time, so stealing a list that way is slow and very visible. |
| What if the Admin's phone is lost? | 4 | The setup QR can be scanned on a second phone. Wrong codes are counted per address, so a stranger guessing can't lock the Admin out. |
| How do you know the three databases agree? | 2 | Press *Check every database*: the same question is translated into each dialect and the masked answers are compared. |

---

## Before you walk in (do all of these)

- [ ] `git pull` on the demo laptop, then rebuild the console (`npm --prefix frontend run build`; `npm.cmd` on Windows) and restart.
- [ ] Demo from the **laptop on localhost**, not AWS: the AWS server still runs an old version.
- [ ] **All three databases** only run on Arman's laptop (`scripts\start.ps1`, not `-SqliteOnly`). On Reyhan's Mac it's SQLite and
      PostgreSQL: say "it supports three, we're showing two".
- [ ] On **Access**, make temporary passwords for the Teller, the Manager and Support. They last 12 hours, so do it that day.
- [ ] Sign in Arman, the Teller, the Manager and Support. The others need a fresh code from his **Kavach approvals** entry,
      so allow 30 seconds apiece. Do it all in **one browser tab and keep it open**: closing it signs everyone out.
      Press *Give Support every open case*.
- [ ] Open http://localhost:8765 in a **new tab** for the cloth: it only hangs where nobody is signed in. It tears once
      per page load, so reload that tab after practising.
- [ ] On **Access**, Arman scans the **Kavach approvals** QR code, once. Without it nobody else can sign in.
- [ ] Scan both of Arman's QR codes on a **second phone**.
- [ ] On **Catalog**, check `transactions.ref_no` says `FREE_TEXT_PII`.
- [ ] Walk through Speaker 4's part once: the request, the yes, the reveal.
- [ ] Browser full screen, zoom 110 to 125% so the back row can read. Sound off, charger in, Wi-Fi off once everyone is signed in.
- [ ] A **screen recording** of the full demo on the laptop. If it dies, keep talking and play the recording.
- [ ] **If the slot is 90 seconds:** Speaker 1 says the three lines, then presses *Show me around* and lets the tour run.

Rehearse it with a timer at least three times. Hand off by name so there's no dead air. Whoever isn't speaking watches the clock and
holds up fingers at 30 seconds left.
