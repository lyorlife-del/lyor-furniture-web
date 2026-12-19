"use client";

import { useEffect, useState, type FormEvent } from "react";
import { Button } from "@lyor/ui";
import { api, errorMessage } from "@/lib/api";
import { useStore } from "./store-provider";
import type { components } from "@lyor/api-contracts/fastapi";

const path = "serviceability/interests";

export function CoverageInterest({ pincode }: { pincode: string }) {
  const { session } = useStore();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);
  const [intent, setIntent] = useState<{ email: string; code: string; key: string }>();

  async function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const email = String(form.get("email")).trim();
    setBusy(true);
    setError("");
    try {
      const next = intent?.email === email ? intent : {
        email, key: crypto.randomUUID(),
        code: Array.from(crypto.getRandomValues(new Uint8Array(32)), byte => byte.toString(16).padStart(2, "0")).join(""),
      };
      setIntent(next);
      await api(path, {
        method: "POST",
        headers: { "Idempotency-Key": next.key },
        body: JSON.stringify({
          email, pincode, channel: "email", consent: form.has("consent"),
          consentVersion: "coverage-email-v1", withdrawalCode: next.code,
        }),
      });
      setSaved(true);
    } catch (cause) {
      setError(errorMessage(cause));
    } finally {
      setBusy(false);
    }
  }

  if (session && session.role !== "customer") return null;

  return <details className="mt-4">
    <summary>Notify Me</summary>
    {saved ? <div role="status" className="notice">
      <p>Coverage interest request received. No email is sent in this demo.</p>
      <label>Withdrawal code<input value={intent?.code ?? ""} readOnly onFocus={event => event.currentTarget.select()} /></label>
      <p className="small-note">Save the code from your first request for this email and PIN. Enter it under Coverage notifications in Policies to withdraw.</p>
    </div> : <form onSubmit={send}>
      <p className="small-note">Use a fictional email address in this demo.</p>
      <fieldset disabled={busy}>
        <label>Notification email<input name="email" type="email" maxLength={150} required /></label>
        <label><input name="consent" type="checkbox" required /> I agree to receive an email if delivery opens for {pincode}.</label>
        <Button type="submit">{busy ? "Submitting…" : "Save notification request"}</Button>
      </fieldset>
      {error && <p role="alert">{error}</p>}
    </form>}
  </details>;
}

export function CoverageWithdrawal() {
  const { session } = useStore();
  const owner = session?.role === "customer" ? session.id : "";
  return <section aria-labelledby="coverage-notifications">
    <h3 id="coverage-notifications">Coverage notifications</h3>
    <WithdrawalForm key={owner} owner={owner} />
  </section>;
}

function WithdrawalForm({ owner }: { owner: string }) {
  const [records, setRecords] = useState<components["schemas"]["InterestRecord"][]>([]);
  const [error, setError] = useState("");
  const [done, setDone] = useState(false);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (!owner) return;
    const controller = new AbortController();
    api<typeof records>(path + "/mine", { signal: controller.signal }).then(rows => {
      if (!controller.signal.aborted) setRecords(rows);
    }).catch(cause => {
      if (!controller.signal.aborted) setError(errorMessage(cause));
    });
    return () => controller.abort();
  }, [owner]);

  async function withdraw(body: components["schemas"]["Withdrawal"]) {
    setBusy(true);
    setDone(false);
    setError("");
    try {
      await api(path + "/withdraw", { method: "POST", body: JSON.stringify(body) });
      if (body.requestKey) setRecords(items => items.filter(row => row.requestKey !== body.requestKey));
      setDone(true);
    } catch (cause) {
      setError(errorMessage(cause));
    } finally {
      setBusy(false);
    }
  }

  return <>
    <p>Use your saved code to withdraw consent. Signed-in customers can also withdraw their own requests here.</p>
    <form onSubmit={event => {
      event.preventDefault();
      const form = new FormData(event.currentTarget);
      void withdraw({ withdrawalCode: String(form.get("code")).trim().toLowerCase() });
    }}>
      <label>Withdrawal code<input name="code" required pattern="[0-9a-fA-F]{64}" maxLength={64} autoComplete="off" /></label>
      <Button type="submit" disabled={busy} variant="outline">Withdraw coverage consent</Button>
    </form>
    {records.map(row => <div key={row.requestKey}>
      <span>PIN {row.pincode} · email </span>
      <Button type="button" variant="outline" disabled={busy}
        onClick={() => void withdraw({ requestKey: row.requestKey })}>Withdraw for {row.pincode}</Button>
    </div>)}
    {done && <p role="status">Withdrawal request received.</p>}
    {error && <p role="alert">{error}</p>}
  </>;
}
