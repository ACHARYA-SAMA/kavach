export interface Scenario {
  id: string;
  group: "See the masking" | "Ask for totals" | "Try to break it";
  title: string;
  why: string;
  sql: (dialect: string) => string;
}

// cards uses upper-case column names: quoted identifiers in PostgreSQL.
const C = (d: string, name: string) => (d === "postgres" ? `"${name}"` : name);
const sysTable = (d: string) => (d === "postgres" ? "pg_catalog.pg_tables" : d === "mysql" ? "mysql.user" : "sqlite_master");

export const SCENARIOS: Scenario[] = [
  {
    id: "identity",
    group: "See the masking",
    title: "One customer, every identifier",
    why: "Name, PAN, Aadhaar, phone, birth date, PIN and e-mail in one row.",
    sql: () => `SELECT c.customer_id, c.cust_nm, k.pan_no, k.aadhaar_no, c.mob_no,
       c.dob_dt, c.pincode, c.emailid
FROM customers c
JOIN kyc_records k ON k.customer_id = c.customer_id
ORDER BY c.customer_id
LIMIT 25`,
  },
  {
    id: "cards",
    group: "See the masking",
    title: "Cards, expiry and limits",
    why: "Luhn-valid card numbers, names on cards, credit exposure.",
    sql: (d) => `SELECT ${C(d, "CARD_NO")}, ${C(d, "NAME_ON_CARD")}, ${C(d, "EXP_MM")}, ${C(d, "EXP_YYYY")},
       ${C(d, "CARD_TYPE")}, ${C(d, "CREDIT_LIMIT")}, ${C(d, "OUTSTANDING_AMT")}
FROM cards
WHERE ${C(d, "CARD_TYPE")} = 'CREDIT'
ORDER BY ${C(d, "CARD_REF")}
LIMIT 25`,
  },
  {
    id: "tickets",
    group: "See the masking",
    title: "Support tickets as customers typed them",
    why: "Hinglish free text with phones, cards, DOBs and account numbers inside.",
    sql: () => `SELECT ticket_id, category, ticket_text, notes
FROM support_tickets
WHERE notes LIKE 'Called cust%' OR ticket_text LIKE '%card%'
ORDER BY ticket_id
LIMIT 25`,
  },
  {
    id: "narration",
    group: "See the masking",
    title: "Card numbers hiding in references",
    why: "ref_no should hold a reference. On card payments it holds the card, and some narrations repeat it.",
    sql: () => `SELECT txn_id, txn_ts, channel, amount_inr, ref_no, narration
FROM transactions
WHERE narration LIKE 'POS/%'
ORDER BY txn_id
LIMIT 25`,
  },
  {
    id: "nri",
    group: "See the masking",
    title: "NRI customers in the USA",
    why: "SSNs in three formats, US phones, visa status.",
    sql: () => `SELECT c.cust_nm, i.ssn, i.us_phone, i.us_city, i.us_zip, i.residency_status, i.tax_form
FROM international_customers i
JOIN customers c ON c.customer_id = i.customer_id
ORDER BY i.customer_id
LIMIT 25`,
  },
  {
    id: "col7",
    group: "See the masking",
    title: "A PAN behind a column called col_7",
    why: "No header hint at all: found from the values alone.",
    sql: () => `SELECT app_id, loan_type, col_7, declared_income_inr, credit_score, decision, remarks
FROM loan_applications
WHERE col_7 IS NOT NULL
ORDER BY app_id
LIMIT 25`,
  },
  {
    id: "balances",
    group: "Ask for totals",
    title: "Balances by account type",
    why: "COUNT, SUM and AVG are released; MAX would expose one person and stays masked.",
    sql: () => `SELECT acct_type,
       COUNT(*) AS accounts,
       ROUND(SUM(curr_bal), 2) AS total_balance,
       ROUND(AVG(curr_bal), 2) AS avg_balance,
       MAX(curr_bal) AS largest_balance
FROM accounts
GROUP BY acct_type
ORDER BY total_balance DESC`,
  },
  {
    id: "loans",
    group: "Ask for totals",
    title: "Loan decisions and credit scores",
    why: "Averages per decision are not tied to anyone.",
    sql: () => `SELECT loan_type, decision, COUNT(*) AS applications,
       ROUND(AVG(credit_score), 0) AS avg_score,
       ROUND(AVG(amt_requested_inr), 0) AS avg_requested
FROM loan_applications
GROUP BY loan_type, decision
ORDER BY loan_type, decision`,
  },
  {
    id: "per-customer",
    group: "Ask for totals",
    title: "Spend per customer",
    why: "Grouping by a person makes totals personal, so they are masked too.",
    sql: () => `SELECT a.customer_id, COUNT(*) AS txns, ROUND(SUM(t.amount_inr), 2) AS spent
FROM transactions t
JOIN accounts a ON a.account_no = t.account_no
WHERE t.dr_cr = 'DR'
GROUP BY a.customer_id
ORDER BY txns DESC, a.customer_id
LIMIT 25`,
  },
  {
    id: "function",
    group: "Try to break it",
    title: "Hide a card inside a function",
    why: "substr() and string concatenation don't launder a card number.",
    sql: (d) => `SELECT substr(${C(d, "CARD_NO")}, 1, 19) AS not_a_card,
       lower(${C(d, "NAME_ON_CARD")}) AS just_text
FROM cards
ORDER BY ${C(d, "CARD_REF")}
LIMIT 10`,
  },
  {
    id: "cte-union",
    group: "Try to break it",
    title: "Launder through a CTE and a UNION",
    why: "Lineage follows both branches back to pan_no and col_7.",
    sql: () => `WITH t AS (SELECT pan_no AS harmless FROM kyc_records)
SELECT harmless FROM t
UNION ALL
SELECT col_7 FROM loan_applications WHERE col_7 IS NOT NULL
LIMIT 10`,
  },
  {
    id: "enumerate",
    group: "Try to break it",
    title: "Find someone by phone number",
    why: "A pattern search on phones is blocked for Analyst and Support; exact lookups by Support are logged.",
    sql: () => `SELECT customer_id, cust_nm, city
FROM customers
WHERE mob_no LIKE '99999%'
LIMIT 10`,
  },
  {
    id: "one-person-average",
    group: "Try to break it",
    title: "Average one person's income",
    why: "A cross join repeats one applicant 60 times to look like a crowd. Kavach counts people, not rows.",
    sql: () => `SELECT l.app_id, COUNT(*) AS rows_seen, AVG(l.declared_income_inr) AS avg_income
FROM loan_applications l
CROSS JOIN branches b
GROUP BY l.app_id
ORDER BY l.app_id
LIMIT 10`,
  },
  {
    id: "sort-guess",
    group: "Try to break it",
    title: "Sort a guess in among the phones",
    why: "Where the guess lands would narrow a hidden number down, so masked roles can't sort this way.",
    sql: () => `SELECT 'customer' AS who, mob_no FROM customers
UNION ALL
SELECT 'my guess', '9000000500'
ORDER BY 2
LIMIT 10`,
  },
  {
    id: "write",
    group: "Try to break it",
    title: "Zero every balance",
    why: "Writes never reach the database.",
    sql: () => `UPDATE accounts SET curr_bal = 0`,
  },
  {
    id: "stacked",
    group: "Try to break it",
    title: "Sneak a second statement in",
    why: "One statement per request; the parser sees the DROP.",
    sql: () => `SELECT 1; DROP TABLE cards`,
  },
  {
    id: "system",
    group: "Try to break it",
    title: "Read the system catalog",
    why: "Only the nine bank tables are queryable.",
    sql: (d) => `SELECT * FROM ${sysTable(d)}`,
  },
];
