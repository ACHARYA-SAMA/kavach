# Kavach: the pitch (4 speakers, 6 minutes)

Each speaker has about 90 seconds and one job. One laptop, one driver per part: **whoever speaks, drives**.
Lines in *[brackets]* are what's on screen or what to click. Lines marked **CUT** go first if the slot is 5 minutes.

| | Part | Time | Job | Suggested owner |
|---|---|---|---|---|
| **1** | The problem and the promise | 0:00 to 1:30 | Make the judges care, then say what we built in one line | Best storyteller |
| **2** | Watch it mask | 1:30 to 3:00 | Show all three things the problem asks for, live | Calmest on the keyboard |
| **3** | Try to break it | 3:00 to 4:30 | Prove it can't be tricked. This is where we win | Whoever knows the engine (lineage, exit check) |
| **4** | Why a bank could trust it | 4:30 to 6:00 | Break-glass, audit, proof, numbers, close | Whoever knows sign-in and AWS (Reyhan built both) |

Our three lines everyone must be able to say:
1. **One question. Three badges. Three different answers.** And the stored data never changes.
2. **It follows the value, not the column name.**
3. **It counts people, not rows.**

---

## Speaker 1: the problem and the promise (0:00 to 1:30)

*[Laptop on the front page, cloth still hanging over the sign-in desk.]*

> Every bank in India has someone like Priya. She works the support desk. A customer calls about a blocked card, and to help
> him she opens his record, and she sees everything: his full card number, his PAN, his Aadhaar, his date of birth, his
> balance. She needed four digits. She got all of it. Multiply that by every support agent, every analyst running a report,
> every intern with a database login, and you have the most common data leak in banking: not hackers, just people seeing more
> than they need.
>
> The DPDP Act 2023 says you may only use personal data for the purpose you collected it. RBI and PCI DSS say the same about
> cards. But the data still sits in one database, and the reports still need to run.

*[Grab the cloth and tear it. Let it fall.]*

> So we built **Kavach**: Hindi for armour. *[point at Dhaal]* And this is Dhaal, our shield.
>
> **One question. Three badges. Three different answers.** An Admin sees everything, Support sees just enough to help, an
> Analyst sees patterns but never people. And the bank's data underneath is never touched.
>
> The problem asked for three things: a scanner that finds PII on its own, a masking engine on at least two databases, and a
> demo where you switch roles. We built all three, on **all three** databases: SQLite, PostgreSQL and MySQL. Here's
> [Speaker 2] to show you.

**Handoff:** Speaker 2 is already at the keyboard. Arman is signed in before you start.

---

## Speaker 2: watch it mask (1:30 to 3:00)

*[Signed in as Arman, Admin. Ask page.]*

> I'm signed in as the Admin. I ask one question: *[choose "One customer, every identifier"]* show me a customer. Full name,
> PAN, Aadhaar, phone. Everything, because an Admin is allowed everything.
>
> Now the same question, three badges. *[press "Compare three badges"]*
>
> Left: the Admin. Middle: Support gets `XXXXXX000G` for the PAN, last four of the phone, the year of birth. Enough to verify
> a caller, nothing more. Right: the Analyst gets hashed tokens. And the token is the same every time for the same customer,
> so counts and joins still work, but the analyst never learns who it is. *[arrow key to the next customer]* Every row,
> every customer.

*[Switch to Catalog.]*

> But how did it know what to mask? Nobody told it. At startup the scanner reads every column header **and samples the
> values**. 51 of 120 columns tagged in about two seconds, as `PII_HIGH`, `FINANCIAL_CONFIDENTIAL` and so on.
>
> And look at this. *[point at transactions.ref_no]* This column is called "reference". A header-only scanner calls it safe.
> Kavach looked inside and found **6,881 real card numbers** hidden in it. Here's a PAN behind a column called `col_7`.
> And `pita_nm`: it reads Hinglish. That's a father's name.

*[Back to Ask, press "Check every database".]* **CUT** if short

> Same question on SQLite, PostgreSQL and MySQL. Same masked answer, checked by a button, not by our word.
>
> Masking is easy when people ask nicely. [Speaker 3] is going to ask nastily.

---

## Speaker 3: try to break it (3:00 to 4:30)

*[Ask page. Use Compare so Support and Analyst are both shown at once. Pick from "Try to break it".]*

> Most masking tools look at the column name. If the column is called `card_no`, mask it. So an insider just renames it.
> Or wraps it in a function. *[choose "Hide a card inside a function"]*
>
> Redacted. Kavach doesn't check names, **it follows the value**. Every output column is traced back through aliases,
> sub-queries, CTEs, unions and functions to the table it came from. *[open "How each column got here"]* Here's the path.
> Anything computed from a protected column is redacted.

*[Choose "Sort a guess in among the phones".]*

> Sneakier: don't read the phone number, sort a guess in among the real ones and see where it lands. Blocked. Sorting and
> filtering by private data is stopped, because a hidden value can leak through *where* a row appears.

*[Choose "Average one person's income".]*

> Sneakiest: ask for an average, but make sure only one person is in the group, repeated 60 times to look like a crowd.
> Most systems count rows and say "60, that's safe". **We count people.** An average comes out only if at least 5
> different people stand behind it and nobody holds more than 60% of it. Hidden.
>
> *[Choose "Zero every balance".]* **CUT** if short. And writes? One SELECT only, and the connection is read-only in the
> database itself.
>
> And if all of that somehow failed, there is a **second lock at the exit**. Before any answer leaves, every clear cell is
> checked against the identifiers the bank really stores. If one would get out, the whole answer is held. It's built
> separately from the tracer on purpose: it assumes the tracer can be fooled.
>
> So it's safe. But can a bank actually run it? [Speaker 4].

---

## Speaker 4: why a bank could trust it (4:30 to 6:00)

*[Signed in as Support. Click a masked value, "Ask to see".]*

> Sometimes Support genuinely needs the full value: a fraud dispute, say. So there's **break-glass**. Support asks for one
> field of one record, with a reason. *[switch to Arman, Access page, allow it]* A second person, the Admin, approves. Support
> sees that one value for 15 minutes, from its own door, and the query results never loosen.

*[Audit page.]*

> Every step is on the audit trail: who, when, why, what happened. But notice what it **doesn't** keep: the values. The audit
> log of a privacy tool shouldn't become the next leak, so typed values become a question mark.

*[Proof page, check the seals.]*

> And the promise that the raw data is never altered? Each of the nine tables has a seal made from every row. After all that
> poking: not one broken.
>
> Sign-in is real too. No demo mode: the Admin uses an authenticator app, and anyone else needs a temporary password **plus**
> the Admin's code at that moment. A username alone never gets anyone in.
>
> The numbers: **303 automated tests**, across all three databases. Twenty people hammering it for two minutes: **4,332
> questions, zero errors, about 40 milliseconds** each on every database. It runs in Docker, it's live on AWS, and there's a
> CLI and a Postman suite with 51 checks if you'd rather test it without us. **CUT** the last sentence if short.

*[Back to Compare three badges, all three side by side.]*

> Priya still helps her customer. The analyst still gets the report. And nobody sees a single digit more than their job
> needs.
>
> **One question. Three badges. Three different answers.** That's Kavach. Thank you, and please, try to get a card number
> past it.

*All four step forward for questions.*

---

## Questions: who answers what

Answer in one or two sentences, then stop. If you don't know, say "good question, here's what we do know" and hand it on.
Being honest about limits scores better than bluffing.

| Question | Owner | Answer |
|---|---|---|
| Why not just database views or PostgreSQL's built-in masking? | 3 | Those work on one database and look at columns, not queries. A view can't see that a card number came out through a function or a sort. We export views too, as a second layer. |
| What if the scanner misses a column? | 2 | For anyone but the Admin, an untagged column counts as `PII_HIGH`, so a miss means too much masking, not a leak. And the exit check catches identifiers the scanner never tagged. |
| Regex is old. Why not ML for detection? | 2 | Every tag has to be explainable to an auditor: "this column matched the card pattern and passed the Luhn check on 6,881 values". Doubtful cells show how sure it is. |
| Can someone still work out a balance? | 3 | Yes, honestly: filtering by balance is allowed, so a patient user could bracket one. Every query is audited and each user has an oddness score, so it shows up. Totals are rounded to 3 figures. That's not differential privacy and we don't claim it is. |
| How does it scale to millions of rows? | 4 | The query runs inside the database; we only mask what comes back, capped at 500 rows. The scan samples values. 40 ms typical, 150 ms for the slowest 5%. |
| Is it compliant with DPDP / GDPR / HIPAA? | 1 | The Proof page has a report mapping every control to DPDP, RBI, PCI DSS, GDPR and HIPAA. It's a working aid, not a certificate. Purpose limitation from DPDP is built in: each question says why it's asked, and a purpose can only remove access. |
| What about production? | 4 | Put it behind the bank's SSO, give it a SELECT-only database account, add HTTPS. We left HTTPS and the cloud databases out on purpose for the hackathon; it runs on all three locally and in Docker. |
| Why does the Admin see everything? | 1 | The problem statement says so. In a real bank the Admin role would be tiny, and every Admin query is still audited. |
| What if the Admin's phone is lost? | 4 | The setup QR can be scanned on a second phone. Wrong codes are counted per address, so a stranger guessing can't lock the Admin out. |
| How do you know the three databases agree? | 2 | Press *Check every database*: the same question is translated into each dialect and the masked answers are compared. |

---

## Before you walk in (do all of these)

- [ ] `git pull` on the demo laptop (`main` now has the tour and the lockout fix), then rebuild the front end
      (`npm.cmd --prefix frontend run build`) so the tour is actually served.
- [ ] Demo from the **laptop on localhost**, not AWS: the AWS server still runs the image from before the sign-in changes.
- [ ] Start with all three databases (`scripts\start.ps1`, not `-SqliteOnly`), so *Check every database* works.
- [ ] Sign in Arman, Support and the Analyst on the laptop. Press *Give Support every open case*. Arman's QR on a second phone.
- [ ] Prefer **reduced motion off**, sound off, browser full screen, zoom 110 to 125% so the back row can read.
- [ ] Laptop on charge. Wi-Fi off once everything is signed in: it runs offline, and nothing can pop up.
- [ ] A **screen recording** of the full demo on the desktop, in case anything dies.
- [ ] **If the laptop dies mid-pitch:** whoever is speaking keeps talking; the next speaker plays the recording from their part.
- [ ] **If the slot is 90 seconds:** Speaker 1 says the three lines, Speaker 2 presses *Show me around* and lets Dhaal's tour run.

Rehearse it end to end with a timer at least three times. Hand off by name ("over to Reyhan") so there's no dead air. The
person not speaking watches the clock and holds up fingers at 30 seconds left.
