"use client";
import Link from "next/link";
import Image from "next/image";
import { use, useCallback, useEffect, useRef, useState } from "react";
import { Button } from "@lyor/ui";
import { IdentityPicker } from "@/components/identity-picker";
import { useStore } from "@/components/store-provider";
import { api, errorMessage } from "@/lib/api";
import { money, type DeliveryReceipt, type Order } from "@/lib/types";
import { deliveryWindowLabel } from "@/lib/delivery-window";
import { StorefrontIntro } from "@/components/storefront-pages";
import { DeliveryLocationButton } from "@/components/delivery-location-button";
import { StorefrontAuth } from "@/components/storefront-auth";
export default function Orders({
  searchParams,
}: {
  searchParams: Promise<{ order?: string }>;
}) {
  const { session } = useStore();
  const selectedOrder = use(searchParams).order;
  return (
    <section className="section-wrap storefront-page">
      <StorefrontIntro
        title={session ? "My Account" : "Welcome to LYOR"}
        branded={!session}
        description={session ? "Your saved pieces, delivery preferences and rental requests." : "A simpler way to make yourself at home."}
      />
      {session ? (
        <>
          <div className="dashboard-overview"><p className="muted">Signed in as {session.name}. This account uses local demo requests.</p></div>
          <div className="storefront-account-cards">
            <div><h2>Your rentals</h2><p>See your requests and their delivery, stock, and payment status.</p><Button asChild><Link href="#rental-history">View rental history</Link></Button></div>
            <div><h2>Your wishlist</h2><p>Keep your favorite pieces together.</p><Button asChild><Link href="/wishlist">Open wishlist</Link></Button></div>
            <div><h2>Delivery location</h2><p>Update where you want to receive your furniture.</p><DeliveryLocationButton className="catalog-delivery" /></div>
          </div>
          <div id="rental-history">
          <OrderHistory
          key={session.id}
          ownerId={session.id}
          selectedOrder={selectedOrder}
          />
          </div>
          <div className="mt-8"><IdentityPicker /></div>
        </>
      ) : (
        <div className="storefront-login">
          <div className="storefront-login-photo"><Image src="/images/home/hero-living.png" alt="A living room with a sofa and warm natural light" fill sizes="(max-width: 760px) 92vw, 45vw" /></div>
          <div>
            <h2>Your home, at your pace.</h2>
            <p className="muted">Save your favorite pieces and keep your rental plans together.</p>
            <StorefrontAuth trigger={<Button className="mt-4">Sign in or create an account</Button>} />
            <div className="storefront-login-note"><strong>Try a demo account</strong><p>Choose a local demo identity to see the account experience.</p></div>
            <details className="storefront-login-options">
              <Button asChild><summary>Continue with demo account</summary></Button>
              <div className="mt-4"><IdentityPicker customersOnly /></div>
            </details>
            <Link href="/noida/rent" className="text-link">Continue browsing</Link>
          </div>
        </div>
      )}
    </section>
  );
}

function OrderHistory({
  ownerId,
  selectedOrder,
}: {
  ownerId: string;
  selectedOrder?: string;
}) {
  const [orders, setOrders] = useState<Order[] | null>(null),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(true);
  const request = useRef<AbortController | null>(null);
  const [cancelling, setCancelling] = useState("");
  const [deliveryReceipt, setDeliveryReceipt] = useState<DeliveryReceipt | null>(null);
  const history = orders?.filter((order) => order.ownerId === ownerId);
  const receipt = history?.find((order) => order.id === selectedOrder);
  const load = useCallback(async () => {
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    setBusy(true);
    setError("");
    try {
      const data = await api<Order[]>("me/orders", {
        signal: controller.signal,
      });
      const selected = data.find(order => order.id === selectedOrder && order.deliveryState.startsWith("demo_hold_"));
      if (selected) {
        const latest = await api<DeliveryReceipt>("delivery/requests/" + encodeURIComponent(selected.id), {
          signal: controller.signal,
        }).catch(() => null);
        if (latest && !controller.signal.aborted) {
          setDeliveryReceipt(latest);
          Object.assign(selected, {
            orderState: latest.orderState, stockState: latest.stockState,
            deliveryState: latest.deliveryState, paymentState: latest.paymentState,
          });
        }
      }
      if (!controller.signal.aborted) setOrders(data);
    } catch (e) {
      if (!controller.signal.aborted) setError(errorMessage(e));
    } finally {
      if (!controller.signal.aborted) setBusy(false);
    }
  }, [selectedOrder]);
  useEffect(() => {
    let mounted = true;
    queueMicrotask(() => {
      if (mounted) void load();
    });
    return () => {
      mounted = false;
      request.current?.abort();
    };
  }, [load]);
  async function cancel(orderId: string) {
    setCancelling(orderId);
    setError("");
    try {
      await api<DeliveryReceipt>("delivery/requests/" + encodeURIComponent(orderId) + "/cancel", { method: "POST" });
      await load();
    } catch (cause) {
      setError(errorMessage(cause));
    } finally {
      setCancelling("");
    }
  }
  return (
    <div className="mt-8" aria-busy={busy}>
      {receipt ? (
        <div className="notice" role="status">
          <strong>Demo request received</strong>
          <p>
            Reference {receipt.id}. See the latest order, stock, payment and
            delivery statuses below.
          </p>
        </div>
      ) : null}
      {history && !error ? (
        <section
          className="dashboard-overview"
          aria-labelledby="account-overview"
        >
          <p className="eyebrow">Your account</p>
          <h2 id="account-overview">Rental dashboard</h2>
          <dl className="dashboard-metrics">
            <div>
              <dt>Rental requests</dt>
              <dd>
                {
                  history.filter((order) =>
                    order.lines.some((line) => line.mode === "rent"),
                  ).length
                }
              </dd>
            </div>
            <div>
              <dt>Requests pending</dt>
              <dd>
                {
                  history.filter((order) => order.orderState === "pending")
                    .length
                }
              </dd>
            </div>
            <div>
              <dt>Payments</dt>
              <dd>Demo · no charges</dd>
            </div>
          </dl>
          <div className="mt-4 flex flex-wrap gap-3">
            <Button asChild variant="outline">
              <Link href="/noida/rent">Browse rentals</Link>
            </Button>
            <Button asChild variant="outline">
              <Link href="/cart">View cart</Link>
            </Button>
          </div>
        </section>
      ) : null}
      <div className="section-heading">
        <h2>Your demo orders.</h2>
        <Button variant="outline" disabled={busy} onClick={() => void load()}>
          {busy ? "Refreshing…" : error ? "Retry orders" : "Refresh status"}
        </Button>
      </div>
      {error ? (
        <p role="alert" className="notice error-notice">
          {error}
        </p>
      ) : null}
      {busy && !orders ? (
        <p role="status" className="notice">
          Loading your demo orders…
        </p>
      ) : null}
      {history?.length === 0 && !error ? (
        <div className="notice">
          No demo orders for this identity yet. Explore a piece, request a
          quote, and try checkout.
        </div>
      ) : null}
      {history?.map((order) => (
        <article
          className={
            order.id === receipt?.id
              ? "order-card order-highlight"
              : "order-card"
          }
          key={order.id}
        >
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h3>Demo request {order.id.slice(0, 8).toUpperCase()}</h3>
            <span
              className="status-pill"
              data-tone={
                order.orderState === "failed"
                  ? "error"
                  : order.orderState === "pending"
                    ? "pending"
                    : "neutral"
              }
            >
              {order.orderState === "confirmed_demo"
                ? "Processed in demo"
                : order.orderState.replaceAll("_", " ")}
            </span>
          </div>
          {order.lines.map((line) => (
            <p className="small-note" key={line.productId + line.mode}>
              {line.name} × {line.quantity} · {line.mode}
            </p>
          ))}
          <div className="status-grid">
            {[
              ["Order", order.orderState],
              ["Payment", order.paymentState],
              ["Stock", order.stockState],
              ["Delivery", order.deliveryState],
            ].map(([name, state]) => (
              <div key={name}>
                <small>{name}</small>
                <span>{state.replaceAll("_", " ")}</span>
              </div>
            ))}
          </div>
          <p>
            {money(order.breakdown.totalPaise)}{" "}
            <span className="small-note inline">· quoted demo total</span>
          </p>
          {order.deliveryState.startsWith("demo_hold_") ? (
            <div>
              <p className="small-note">Address PIN matched. Physical address verification is pending.</p>
              {deliveryReceipt?.id === order.id && (
                <>
                  <p className="small-note">Requested window {deliveryWindowLabel(deliveryReceipt.window)}</p>
                  {order.deliveryState === "demo_hold_pending" && (
                    <p className="small-note">
                      Demo hold expires at {new Date(deliveryReceipt.holdExpiresAt).toLocaleTimeString("en-IN", {
                        timeZone: "Asia/Kolkata", hour: "numeric", minute: "2-digit",
                      })} IST.
                    </p>
                  )}
                </>
              )}
              {order.deliveryState === "demo_hold_pending" && (
                <Button variant="outline" disabled={Boolean(cancelling)} onClick={() => void cancel(order.id)}>
                  {cancelling === order.id ? "Cancelling…" : "Cancel demo delivery request"}
                </Button>
              )}
            </div>
          ) : order.externalId ? (
            <p className="small-note">
              Local mock ERP reference: {order.externalId}
            </p>
          ) : (
            <p className="small-note">
              Awaiting the separate demo worker. No external booking has
              occurred.
            </p>
          )}
          {order.failureReason ? (
            <p role="alert" className="notice error-notice">
              {order.failureReason}. Staff can inspect the integration
              exception.
            </p>
          ) : null}
          <p className="small-note">No money has been collected.</p>
        </article>
      ))}
    </div>
  );
}
