// For the screenshot, audit and Postman scripts only: a session made with the server's own secret, so a script can look at
// the console without someone reading out authenticator codes. It needs what only the server's operator has
// (KAVACH_SECRET, or the backend/state/secret.key file), so it opens no new way in. People sign in on the sign-in page.
import { createHmac } from "node:crypto";
import { existsSync, readFileSync } from "node:fs";

const keyFile = new URL("../backend/state/secret.key", import.meta.url);

export function secret() {
  if (process.env.KAVACH_SECRET) return process.env.KAVACH_SECRET;
  if (existsSync(keyFile)) return readFileSync(keyFile, "utf8").trim();
  return null;
}

/** A two-hour session for one person on the staff file, in the server's token format: username.expiry.how.signature */
export function mint(username, hours = 2) {
  const key = secret();
  if (!key) throw new Error("No KAVACH_SECRET and no backend/state/secret.key: start the server once first.");
  const payload = `${username}.${Math.floor(Date.now() / 1000) + hours * 3600}.totp`;
  return `${payload}.${createHmac("sha256", key).update(payload).digest("base64url")}`;
}

export const STAFF = { Admin: "arman", Support: "support", Analyst: "analyst", Teller: "teller", Manager: "manager" };

/** Support sees only assigned customers: hand them every open case, as the Admin would on the Access page. */
export async function openCases(base) {
  const r = await fetch(`${base}/api/assignments/open-cases`, {
    method: "POST", headers: { Authorization: `Bearer ${mint(STAFF.Admin)}`, "Content-Type": "application/json" },
    body: JSON.stringify({ username: STAFF.Support }),
  });
  if (!r.ok) throw new Error(`Couldn't hand Support the open cases: ${r.status} ${await r.text()}`);
}
