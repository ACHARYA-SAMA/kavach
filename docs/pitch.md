# Kavach: the pitch (4 speakers, 6 minutes)

Shaped by the judges' feedback: **a strong story first, the product in one minute, then the solution: architecture and
how it works.** Each speaker has 90 seconds. Lines in *[brackets]* are what to click or show. **CUT** lines go first if
you're running long.

| | Part | Time | What it does | Knows the code for |
|---|---|---|---|---|
| **1** | The story | 0:00 to 1:30 | Makes the room feel the problem. No product yet | purposes, compliance report, DPDP |
| **2** | Meet Kavach | 1:30 to 3:00 | The product in **60 seconds**, then the scanner | scanner, detectors, masking |
| **3** | How it's built | 3:00 to 4:30 | Architecture and the nine steps, on two slides | lineage, engine, connectors |
| **4** | Try to break it | 4:30 to 6:00 | Live attacks, the second lock, proof, numbers, close | exit check, break-glass, sign-in, audit, deployment |

**What's on screen:** the app in one browser tab (cloth still hanging), [docs/architecture.html](architecture.html) in the
next tab, full screen (F11). Ctrl+Tab switches between them. Arrow keys move between the two slides.

Three lines all four of us must be able to say:
1. **One question. Three badges. Three different answers.** And the stored data never changes.
2. **It follows the value, not the column name.**
3. **It counts people, not rows.**

---

## Speaker 1: the story (0:00 to 1:30)

*[Screen: the cloth hanging over the front door. Don't touch the laptop. Walk forward, speak slowly, pause at the
line breaks.]*

> Let me tell you about Meera aunty. Sixty-three, a retired schoolteacher in Pune.
>
> One afternoon her phone rings. "Namaste ma'am, I'm calling from your bank. Your card ending 6791 has been blocked."
>
> Meera is careful. She doesn't trust strangers on the phone. So he proves who he is. He reads out her date of birth. Her PAN
> number. Her address in Kothrud. The branch where she opened her account in 1998.
>
> Every detail is right. So when he says, "I'm sending you a code, just read it back to me," she does.
>
> Eleven minutes later, her life savings are gone.
>
> *[pause]*
>
> Here's what should scare every bank in this room. **Nobody was hacked.** No firewall broken, no password stolen. Those
> details came from *inside*: from a screen at a support desk, where someone whose job needed four digits could see all
> sixteen. Banks have thousands of people like that. Each one is a leak waiting to happen. And under India's DPDP Act, one
> such leak can cost a bank up to **250 crore rupees**.
>
> So we asked a simple question. What if the database itself knew **who** was asking, and **why**, and showed them only
> what their job needs?
>
> *[turn to the screen]* We built that.

**Handoff:** Speaker 2 is already at the laptop. Don't say "over to"; the cloth tearing *is* the handoff.

*If a judge asks: Meera is a made-up person, but this is how calls like hers work: the fraudster wins trust with
details that should never have left the bank. Don't present it as one real case.*

---

## Speaker 2: meet Kavach (1:30 to 3:00)

### The product, 60 seconds (1:30 to 2:30)

*[Grab the cloth and tear it. Let it fall. Arman is already signed in.]*

> This is **Kavach**: Hindi for armour. And this is Dhaal, our shield.
>
> Kavach sits between a bank's staff and its databases. **One question. Three badges. Three different answers.**

*[Ask page, "One customer, every identifier", press "Compare three badges".]*

> Same customer, same question. The **Admin** sees everything. **Support** sees just enough to help a caller: the PAN as
> `XXXXXX000G`, the last four of the phone, the year of birth. The **Analyst** sees patterns but never people: identifiers
> become hashed tokens, the same token every time, so counts and joins still work. And the bank's data underneath is never
> touched.
>
> Real banks have more than three badges, so we added two: a **Teller** and a **Branch Manager**, who only ever see their
> own branch's customers.
>
> The problem asked for three things: a scanner that finds private data on its own, a masking engine on at least two
> databases, and a demo where you switch roles. We built all three, and it runs on **all three** databases: SQLite,
> PostgreSQL and MySQL.

### How it knows what's private, 30 seconds (2:30 to 3:00)

*[Catalog page. Point at `transactions.ref_no`.]*

> Nobody told Kavach where the secrets are. It reads every column: the header **and** a sample of the values. This column is
> called "reference". Look inside: **6,881 real card numbers**, each one passing the card checksum. Here's a PAN behind a
> column called `col_7`, and `pita_nm`, which is Hinglish for father's name. 51 of 120 columns tagged in two seconds.
>
> So that's *what* it does. [Speaker 3] will show you *how*.

---

## Speaker 3: how it's built (3:00 to 4:30)

*[Ctrl+Tab to the architecture slides. Slide 1: "How Kavach is built".]*

> Three layers. On the left, people: an Admin who signs in with an authenticator app, and everyone else, who needs a
> temporary password **plus** the Admin's approval. On the right, the bank's databases, opened **read-only at the database
> level**, so even a query that got past us couldn't change a row.
>
> In the middle, the Kavach engine, in Python. Its heart is a SQL parser, sqlglot, which reads every query in that
> database's own grammar.

*[Right arrow. Slide 2: "One question, start to finish".]*

> Every question goes through these nine steps, in about 40 milliseconds. Three ideas matter.
>
> **One: we never run what you typed.** We parse it, allow exactly one SELECT on the bank's nine tables, and run a copy
> **rebuilt from the parse tree**. Comments, second statements, tricks hidden in the text: gone.
>
> **Two: we follow the value, not the column name.** Every output column is traced back through aliases, sub-queries,
> unions and functions to the table it came from. Then its tag, the person's role and their purpose decide the mask:
> partial, hashed, banded or redacted. Anything *computed* from private data is redacted.
>
> **Three: when in doubt, we fail closed.** Can't prove where a column came from? Redacted. A column the scanner never saw?
> Treated as the most sensitive kind.
>
> **CUT** And step 9: every question is audited, who, why and what happened, but never the values.
>
> That's the design. Now [Speaker 4] is going to try to break it.

---

## Speaker 4: try to break it (4:30 to 6:00)

*[Ctrl+Tab back to the app. Ask page, Compare view, the "Try to break it" questions.]*

> Let's be the insider. Most masking tools look at the column name, so I'll hide a card number inside a function.
> *[choose "Hide a card inside a function"]* Redacted, for Support and the Analyst. *[open "How each column got here"]* Here's
> the path it followed.
>
> Sneakier: *[choose "Average one person's income"]* I ask for an average, but only one person is in the group, repeated
> 60 times to look like a crowd. Most systems count rows. **We count people.** A total comes out only if 5 different people
> stand behind it and nobody holds more than 60%. Hidden.
>
> And if someone ever fools all of that, there's a **second lock at the exit**: every value still in the clear is checked
> against the identifiers the bank really stores. One match, and the whole answer is held.
>
> **CUT** When Support truly needs a full value, there's **break-glass**: one field, one record, fifteen minutes, approved by
> a second person.

*[Proof page, check the seals.]*

> And the promise that the data is never touched? Every table is sealed with a hash of every row. After all that: not one
> broken.
>
> **315 automated tests** on all three databases. Twenty people at once for two minutes: **4,332 questions, zero errors,
> about 40 milliseconds** each. One Docker image, live on AWS.

*[Back to Compare three badges.]*

> Remember Meera? If her bank had run Kavach, the person behind that support desk would have seen `XXXXXX000G`. The
> caller would have had nothing to prove himself with.
>
> **One question. Three badges. Three different answers.** That's Kavach. Thank you, and please: try to get a card number
> past it.

*All four step forward for questions.*

---

## Questions: who answers what

Answer in one or two sentences, then stop. Deeper answers are in [docs/codebase-guide.md](codebase-guide.md). If you
don't know, say "good question, here's what we do know" and hand it on. Honest limits score better than bluffing.

| Question | Owner | Answer |
|---|---|---|
| Is Meera's story real? | 1 | She's made up; the pattern is real. Fraudsters win trust with details that should never have left the bank. |
| Is it compliant with DPDP / GDPR / HIPAA? | 1 | The Proof page has a report mapping each control to DPDP, RBI, PCI DSS, GDPR and HIPAA. A working aid, not a certificate. DPDP purpose limitation is built in: each question says why it's asked, and a purpose can only remove access. |
| Why does the Admin see everything? | 1 | The problem statement says so. In a real bank that role is tiny, and every Admin query is audited too. |
| What if the scanner misses a column? | 2 | For anyone but the Admin, an unscanned column counts as `PII_HIGH`, so a miss means more masking, not a leak. And the exit check catches identifiers no matter how they're tagged. |
| Why rules and not machine learning? | 2 | Every tag must be explainable to an auditor: "6,881 of the sampled values are card numbers that pass the Luhn check". It's also fast and gives the same answer every time. |
| Can the hashed tokens be reversed? | 2 | No. It's a keyed HMAC with a server secret, not a plain hash, so you can't hash every phone number and match them. |
| Why not database views or built-in masking? | 3 | They work on one database and look at columns, not queries. A view can't see a card number leave through a function or a sort. We export views per role too, as a second layer. |
| How do the three databases agree? | 3 | sqlglot parses each in its own grammar. *Check every database* translates the question to the others, runs it under the same badge, and compares the masked answers. |
| Does it scale to millions of rows? | 3 | The database still does the heavy work: filtering, joining, sorting. We only mask what comes back, at most 500 rows, with an 8-second timeout. About 40 ms typical. |
| Can someone still work out a balance? | 4 | Honestly, yes: filtering by balance is allowed, so a patient user could narrow one down. It's audited and raises their oddness score. Rounding totals to 3 figures isn't differential privacy, and we don't claim it is. |
| What about production? | 4 | Plug in the bank's single sign-on, use a SELECT-only database account, add HTTPS. We left HTTPS and cloud databases out on purpose; the engine doesn't change. |
| Who approves a Teller's request to see a value? | 4 | The Admin, or the Manager of that Teller's own branch. A Manager can never approve their own request. |
| What if the Admin's phone is lost? | 4 | The setup QR can be scanned on a second phone. Wrong codes are counted per address, so a stranger guessing can't lock the Admin out. |

---

## Before you walk in

- [ ] Each of us reads [docs/codebase-guide.md](codebase-guide.md), and opens the files for our own part (table at the top).
- [ ] `git pull` on the demo laptop and rebuild the front end: `npm.cmd --prefix frontend run build`.
- [ ] Demo from the **laptop on localhost**, not AWS: the AWS server still runs the version from before the sign-in changes.
- [ ] Start all three databases (`scripts\start.ps1`, not `-SqliteOnly`).
- [ ] Sign in Arman, Support and the Analyst on the laptop; press *Give Support every open case*; Arman's QR on a second phone.
- [ ] Tab 1: the app on the front page, cloth still hanging. Tab 2: `docs/architecture.html`. F11 for full screen.
- [ ] Zoom 110 to 125% so the back row can read. Laptop on charge. Wi-Fi off once everyone is signed in: it all runs offline.
- [ ] A screen recording of the whole demo on the desktop. **If the laptop dies:** keep talking; the next speaker plays it.
- [ ] **If you only get 90 seconds:** Speaker 1 tells the story in four lines, Speaker 2 presses *Show me around*.

Rehearse with a timer three times. Speaker 1 learns the story by heart: no reading. Whoever isn't speaking holds up
fingers when 30 seconds are left.
