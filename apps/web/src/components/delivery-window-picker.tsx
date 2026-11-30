"use client";

import { useEffect, useState } from "react";
import { Button } from "@lyor/ui";
import { api, errorMessage } from "@/lib/api";
import { deliveryRange, deliveryWindowLabel } from "@/lib/delivery-window";
import type { DeliveryWindow } from "@/lib/types";

export function DeliveryWindowPicker({ pin, disabled, selected, onChange }: {
  pin: string;
  disabled: boolean;
  selected: string;
  onChange: (slot: string) => void;
}) {
  const [result, setResult] = useState<{ items: DeliveryWindow[]; reasonCode: string | null }>();
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    api<NonNullable<typeof result>>("serviceability/slots?" + deliveryRange(pin), {
      signal: controller.signal,
    }).then(windows => {
      if (!controller.signal.aborted) setResult(windows);
    }).catch(cause => {
      if (!controller.signal.aborted) setError(errorMessage(cause));
    });
    return () => controller.abort();
  }, [pin, revision]);

  return <div className="mt-4">
    {error ? <p role="alert">{error}</p> : !result ? <p role="status">Checking delivery windows…</p>
      : result.items.length ? <>
        <label htmlFor="delivery-window">Delivery window</label>
        <select id="delivery-window" value={selected} disabled={disabled} required
          onChange={event => onChange(event.target.value)}>
          <option value="">Choose a window</option>
          {result.items.map(window => <option key={window.id} value={window.id}>{deliveryWindowLabel(window)}</option>)}
        </select>
      </> : <p role="status">{result.reasonCode === "no_slots"
        ? "No delivery windows are available for this PIN in the next 14 days."
        : "Delivery is currently unavailable for this PIN. Change the PIN or try again."}</p>}
    <Button type="button" variant="outline" disabled={disabled || (!error && !result)} onClick={() => {
      onChange("");
      setResult(undefined);
      setError("");
      setRevision(value => value + 1);
    }}>Refresh delivery windows</Button>
  </div>;
}
