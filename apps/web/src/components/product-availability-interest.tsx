"use client";

import { useState } from "react";
import { Button } from "@lyor/ui";
import { api, errorMessage } from "@/lib/api";

export function ProductAvailabilityInterest({ slug, deliveryUpdates = false }: { slug: string; deliveryUpdates?: boolean }) {
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState("");

  return <details id="availability-interest">
    <summary>{deliveryUpdates ? "Check delivery availability" : "Notify me when available"}</summary>
    {saved ? <p role="status">Your notification request was saved.</p> : (
      <form onSubmit={async event => {
        event.preventDefault();
        const body = new FormData(event.currentTarget);
        setBusy(true);
        setError("");
        try {
          const result = await api<{ saved: boolean }>(`products/${encodeURIComponent(slug)}/availability-interest`, {
            method: "POST", body: JSON.stringify({ email: body.get("email"), consent: body.has("consent") }),
          });
          if (result.saved) setSaved(true);
          else setError("The request has not been saved. Try again.");
        } catch (cause) {
          setError(errorMessage(cause));
        } finally {
          setBusy(false);
        }
      }}>
        <label>Email<input name="email" type="email" maxLength={150} autoComplete="email" required /></label>
        <label><input name="consent" type="checkbox" required /> {deliveryUpdates ? "Email me about delivery availability for this product." : "Email me when this product is available."}</label>
        <Button type="submit" disabled={busy}>{busy ? "Saving…" : "Save notification request"}</Button>
        {error && <p role="alert">{error}</p>}
      </form>
    )}
  </details>;
}
