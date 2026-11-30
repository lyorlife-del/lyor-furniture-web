"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Button } from "@lyor/ui";
import { api, ApiError, errorMessage } from "@/lib/api";
import type { components } from "@lyor/api-contracts/fastapi";

type Dashboard = components["schemas"]["Dashboard"];
type Zone = components["schemas"]["Zone"];
type Membership = components["schemas"]["Membership"];
type Capacity = components["schemas"]["Capacity"];
type Section = "zones" | "memberships" | "slots";
type Change = Omit<components["schemas"]["ZoneChange"], "expectedRevision" | "reason">
  | Omit<components["schemas"]["MembershipChange"], "expectedRevision" | "reason">
  | Omit<components["schemas"]["SlotChange"], "expectedRevision" | "reason">;

const path = "admin/serviceability";
const read = (pin: string, signal?: AbortSignal) =>
  api<Dashboard>(path + (pin ? "?pincode=" + encodeURIComponent(pin) : ""), { signal });
const field = (form: FormData, name: string) => String(form.get(name) ?? "");
const indiaTime = (value: string) =>
  new Date(Date.parse(value) + 330 * 60000).toISOString().slice(0, 16);
const instant = (value: string, existing?: string | null) =>
  existing && value === indiaTime(existing) ? existing : value + ":00+05:30";
const formatted = new Intl.DateTimeFormat("en-IN", { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Kolkata" });

export function DeliveryAdmin() {
  const [data, setData] = useState<Dashboard | null>(null);
  const [pin, setPin] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    read("", controller.signal).then(setData).catch(cause => {
      if (!controller.signal.aborted) setError(errorMessage(cause));
    });
    return () => controller.abort();
  }, []);
  const load = useCallback(async (value: string) => {
    setBusy(true);
    setError("");
    try {
      setData(await read(value));
      setPin(value);
    } catch (cause) {
      setError(errorMessage(cause));
    } finally {
      setBusy(false);
    }
  }, []);

  async function save(event: FormEvent<HTMLFormElement>, section: Section, id: string | undefined,
                      payload: (form: FormData) => Change, inspect = pin) {
    event.preventDefault();
    if (!data || busy) return;
    const form = new FormData(event.currentTarget);
    const change = payload(form);
    setBusy(true);
    setMessage("");
    setError("");
    try {
      await api(path + "/" + section + (id ? "/" + encodeURIComponent(id) : ""), {
        method: id ? "PATCH" : "PUT",
        body: JSON.stringify({ ...change, expectedRevision: data.revision, reason: field(form, "reason") }),
      });
      setMessage("Delivery configuration saved.");
      await load("pincode" in change ? change.pincode : inspect);
    } catch (cause) {
      if (cause instanceof ApiError && cause.status === 409) await load(pin);
      setError(errorMessage(cause));
    } finally {
      setBusy(false);
    }
  }

  function actions() {
    return <>
      <label>Reason for change<input name="reason" required minLength={3} maxLength={240} /></label>
      <Button disabled={busy} type="submit">Save change</Button>
    </>;
  }

  function zoneChoices(value?: string) {
    return <label>Zone<select name="zone" defaultValue={value ?? ""} required>
      <option value="" disabled>Choose a zone</option>
      {data?.zones.map(zone => <option key={zone.id} value={zone.id}>{zone.name}</option>)}
    </select></label>;
  }

  function zoneForm(zone?: Zone) {
    return <form className="panel" onSubmit={event => save(event, "zones", zone?.id, form => ({
      cityId: zone?.city_id ?? field(form, "city"), name: field(form, "name"),
      active: form.has("active"), status: field(form, "status") as Zone["operational_status"],
    }))}>
      <fieldset disabled={busy}>
        <label>Approved city<select name="city" defaultValue={zone?.city_id ?? ""} disabled={Boolean(zone)} required>
          <option value="" disabled>Choose a city</option>
          {data?.cities.map(city => <option key={city.id} value={city.id}>{city.name}</option>)}
        </select></label>
        <label>Zone name<input name="name" defaultValue={zone?.name} required maxLength={120} /></label>
        <label>Operational status<select name="status" defaultValue={zone?.operational_status ?? "paused"}>
          <option value="open">Open</option><option value="paused">Paused</option><option value="closed">Closed</option>
        </select></label>
        <label><input type="checkbox" name="active" defaultChecked={zone?.active ?? false} /> Enabled</label>
        {actions()}
      </fieldset>
    </form>;
  }

  function membershipForm(mapping?: Membership) {
    return <form className="panel" onSubmit={event => save(event, "memberships", mapping?.id, form => ({
      zoneId: mapping?.zone_id ?? field(form, "zone"), pincode: field(form, "pin"),
      active: !mapping || form.has("active"),
      effectiveFrom: instant(field(form, "from"), mapping?.effective_from),
      effectiveUntil: field(form, "to") ? instant(field(form, "to"), mapping?.effective_until) : null,
    }))}>
      <fieldset disabled={busy}>
        {mapping ? <p>{data?.zones.find(zone => zone.id === mapping.zone_id)?.name}</p> : zoneChoices()}
        <label>Mapped PIN<input name="pin" inputMode="numeric" defaultValue={mapping?.pincode ?? pin}
          pattern="[1-9][0-9]{5}" readOnly={Boolean(mapping)} required /></label>
        <label>Effective from (IST)<input name="from" type="datetime-local"
          defaultValue={indiaTime(mapping?.effective_from ?? new Date().toISOString())} required /></label>
        <label>Effective until (IST)<input name="to" type="datetime-local"
          defaultValue={mapping?.effective_until ? indiaTime(mapping.effective_until) : undefined} /></label>
        {mapping && <label><input type="checkbox" name="active" defaultChecked={mapping.active} /> Active mapping</label>}
        {actions()}
      </fieldset>
    </form>;
  }

  function slotForm(slot?: Capacity) {
    return <form className="panel" onSubmit={event => save(event, "slots", slot?.id, form => ({
      zoneId: slot?.zone_id ?? field(form, "zone"), startsAt: slot?.starts_at ?? instant(field(form, "start")),
      endsAt: slot?.ends_at ?? instant(field(form, "end")), capacity: Number(field(form, "capacity")), open: form.has("open"),
    }))}>
      <fieldset disabled={busy}>
        {slot ? <p>Held {slot.reserved} of {slot.capacity} requests.</p> : <>
          {zoneChoices()}
          <label>Window starts (IST)<input name="start" type="datetime-local" required /></label>
          <label>Window ends (IST)<input name="end" type="datetime-local" required /></label>
        </>}
        <label>Request capacity<input name="capacity" type="number" required min={slot?.reserved ?? 0}
          max={1000} defaultValue={slot?.capacity ?? 1} /></label>
        <label><input type="checkbox" name="open" defaultChecked={slot?.open ?? false} /> Open for requests</label>
        {actions()}
      </fieldset>
    </form>;
  }

  return <section className="mt-8" aria-labelledby="delivery-operations" aria-busy={busy || (!data && !error)}>
    <h2 id="delivery-operations">Delivery operations</h2>
    <Button variant="outline" disabled={busy} onClick={() => void load(pin)}>Refresh delivery settings</Button>
    {message && <p role="status">{message}</p>}
    {error && <p className="notice error-notice" role="alert">{error}</p>}
    {!data ? !error && <p role="status">Loading delivery settings…</p> : <>
      <p className="small-note">{data.synthetic ? "Synthetic demo reference" : "Reviewed postal reference"} {data.reference} · Revision {data.revision}</p>
      <h3>Delivery zones</h3>
      {data.zones.map(zone => <details key={zone.id}>
        <summary>{zone.name} · {zone.active ? zone.operational_status : "disabled"}</summary>
        <div key={data.revision}>{zoneForm(zone)}</div>
      </details>)}
      <details><summary>Add zone</summary><div key={data.revision}>{zoneForm()}</div></details>
      <h3>PIN eligibility and mappings</h3>
      <form onSubmit={event => { event.preventDefault(); void load(field(new FormData(event.currentTarget), "pin")); }}>
        <label>Inspect PIN<input name="pin" inputMode="numeric" pattern="[1-9][0-9]{5}" required /></label>
        <Button type="submit" disabled={busy}>Inspect delivery PIN</Button>
      </form>
      {data.decision && <p role="status">{data.decision.pincode} · {data.decision.message}</p>}
      {data.memberships.map(mapping => <details key={mapping.id}>
        <summary>{mapping.pincode} · {mapping.active ? "Active mapping" : "Inactive mapping"} · {formatted.format(new Date(mapping.effective_from))}</summary>
        <div key={data.revision}>{membershipForm(mapping)}</div>
      </details>)}
      <details><summary>Add approved PIN mapping</summary><div key={data.revision + ":" + pin}>{membershipForm()}</div></details>
      <h3>Delivery capacity</h3>
      {data.slots.map(slot => <details key={slot.id}>
        <summary>{formatted.format(new Date(slot.starts_at))} IST · {data.zones.find(zone => zone.id === slot.zone_id)?.name}
          {" · "}{slot.open ? "Open" : "Closed"} · {slot.reserved}/{slot.capacity} held</summary>
        <div key={data.revision}>{slotForm(slot)}</div>
      </details>)}
      <details><summary>Add capacity window</summary><div key={data.revision}>{slotForm()}</div></details>
      <h3>Recent configuration changes</h3>
      {data.recentChanges.map(change => <details key={change.id}>
        <summary>{formatted.format(new Date(change.timestamp))} IST · {change.actor} · {change.action.replace("serviceability.", "").replaceAll("_", " ")}</summary>
        <pre className="overflow-auto text-sm">{JSON.stringify(change.detail, null, 2)}</pre>
      </details>)}
    </>}
  </section>;
}
