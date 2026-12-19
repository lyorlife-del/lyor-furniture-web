"use client";
import Link from "next/link";
import Image from "next/image";
import { Minus, Plus } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Button } from "@lyor/ui";
import { useStore } from "@/components/store-provider";
import { PriceSummary } from "@/components/price-summary";
import { IdentityPicker } from "@/components/identity-picker";
import { StorefrontIntro } from "@/components/storefront-pages";
import { StorefrontAuth } from "@/components/storefront-auth";
import { storeQuote, useCurrentQuote } from "@/lib/hooks";
import { api, errorMessage } from "@/lib/api";
import { DeliveryLocationButton } from "@/components/delivery-location-button";
import { DeliveryWindowPicker } from "@/components/delivery-window-picker";
import {
  money,
  rentalPrice,
  rentalTenure,
  rentalTenures,
  type Line,
} from "@/lib/types";
export default function CartPage() {
  const {
    buyEnabled,
    enquiryEmail,
    demoCheckoutEnabled,
    cart,
    cartState,
    pin,
    cataloguePin,
    deliveryCheckout,
    refreshCart,
    saveLines,
    session,
    notify,
    requestQuote,
  } = useStore();
  const [input, setInput] = useState(""),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  const [sentRequest, setSentRequest] = useState<{ cartId: string; revision: number; receiptId: string } | null>(null);
  const quoteRequest = useRef<AbortController | null>(null);
  const scope = (session?.id ?? "") + ":" + cataloguePin;
  const [window, setWindow] = useState({ scope, id: "" });
  if (window.scope !== scope) setWindow({ scope, id: "" });
  const slotId = window.scope === scope ? window.id : "";
  const [warning, setWarning] = useState<{ pin: string; cart: typeof cart; message: string } | null>(null);
  useEffect(() => {
    if (!cataloguePin || !cart?.lines.length) return;
    const controller = new AbortController();
    const deliveryLines = cart.lines.filter(line => line.mode === "rent"
      ? !line.productId.startsWith("odoo-live-")
      : buyEnabled);
    if (!deliveryLines.length) return;
    api<{ unavailable: string[]; message: string | null }>("serviceability/cart-availability", {
      method: "POST", body: JSON.stringify({ pincode: cataloguePin, lines: deliveryLines }), signal: controller.signal,
    }).then(result => {
      const names = cart.products.filter(p => result.unavailable.includes(p.id)).map(p => p.name);
      if (!controller.signal.aborted) setWarning({ pin: cataloguePin, cart, message: [result.message, names.join(", ")].filter(Boolean).join(" ") });
    }).catch(() => {
      if (!controller.signal.aborted) setWarning({ pin: cataloguePin, cart, message: "Availability could not be checked for this PIN." });
    });
    return () => controller.abort();
  }, [buyEnabled, cart, cataloguePin]);
  const quote = useCurrentQuote(cart, session, pin);
  const products = new Map(
    cart?.products?.map((product) => [product.id, product]),
  );
  const unavailable = (id: string) => !products.has(id) || products.get(id)?.available === false;
  const lines = cart?.lines ?? [];
  const rentalLines = lines.filter(line => line.mode === "rent");
  const odooRequest = rentalLines.some(line => line.productId.startsWith("odoo-live-"));
  const hasHiddenPurchases = !buyEnabled && rentalLines.length < lines.length;
  const hasUnavailable = lines.some(line => unavailable(line.productId));
  const validQuote = !hasUnavailable && !hasHiddenPurchases && quote && Boolean(quote.delivery) === deliveryCheckout ? quote : null;
  const canEnquire = rentalLines.length > 0 && !rentalLines.some(line => unavailable(line.productId)) &&
    (odooRequest || !cataloguePin || (warning?.cart === cart && warning.pin === cataloguePin && !warning.message));
  const requestSent = sentRequest && sentRequest.cartId === cart?.id && sentRequest.revision === cart.revision;
  const enquiryHref = session?.role === "customer" && canEnquire && enquiryEmail
    ? `mailto:${enquiryEmail}?subject=${encodeURIComponent("LYOR rental enquiry")}&body=${encodeURIComponent([
      "Hello LYOR, I would like to enquire about renting:",
      ...rentalLines.map(line => `${line.quantity} × ${products.get(line.productId)?.name} (${line.variantId}, ${line.tenure} months)`),
      ...(cataloguePin || pin ? [`Delivery PIN: ${cataloguePin || pin}`] : []),
    ].join("\r\n"))}`
    : "";
  useEffect(() => {
    return () => quoteRequest.current?.abort();
  }, []);
  async function change(
    index: number,
    update: Partial<Pick<Line, "quantity" | "tenure">>,
  ) {
    if (!cart) return;
    setBusy(true);
    setError("");
    try {
      await saveLines(
        cart.lines.flatMap((line, i) =>
          i !== index
            ? [line]
            : update.quantity === 0
              ? []
              : [{ ...line, ...update }],
        ),
      );
      notify("Cart updated. Request a fresh quote.");
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }
  async function submitQuote(event: React.FormEvent) {
    event.preventDefault();
    if (hasUnavailable || hasHiddenPurchases || odooRequest) return;
    if (!cart || quoteRequest.current) return;
    const controller = new AbortController();
    quoteRequest.current = controller;
    setBusy(true);
    setError("");
    storeQuote(null);
    try {
      await requestQuote(deliveryCheckout ? cataloguePin : input || pin, controller.signal, slotId);
    } catch (e) {
      if (!controller.signal.aborted) setError(errorMessage(e));
    } finally {
      quoteRequest.current = null;
      if (!controller.signal.aborted) setBusy(false);
    }
  }
  async function submitRentalRequest(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!cart || !canEnquire || !odooRequest || busy || requestSent) return;
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError("");
    try {
      const result = await api<{ receiptId: string }>("rental-enquiries", {
        method: "POST",
        body: JSON.stringify({ cartId: cart.id, cartRevision: cart.revision, phone: form.get("phone"), pin: form.get("pin") }),
      });
      setSentRequest({ cartId: cart.id, revision: cart.revision, receiptId: result.receiptId });
    } catch (error) {
      setError(errorMessage(error));
    } finally {
      setBusy(false);
    }
  }
  async function removeHiddenPurchases() {
    setBusy(true);
    setError("");
    try {
      await saveLines(rentalLines);
    } catch (error) {
      setError(errorMessage(error));
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="section-wrap storefront-page">
      <StorefrontIntro title="Your rental cart" description="A considered home starts with a few good pieces." />
      {demoCheckoutEnabled && !odooRequest && cart?.lines.length ? (
      <div className="demo-callout">
        Local demo · Prices, availability and taxes are synthetic. No real
        reservation or payment is made.
      </div>
      ) : null}
      {cartState.status === "loading" ? (
        <div className="panel" role="status">
          Loading your cart…
        </div>
      ) : cartState.status === "error" ? (
        <div className="panel">
          <p role="alert">{cartState.message}</p>
          <Button variant="outline" onClick={() => void refreshCart()}>
            Retry cart
          </Button>
        </div>
      ) : !cart?.lines.length ? (
        <>
          <div className="storefront-empty">
            <h2>Items in your cart <strong>0</strong></h2>
            <p>Your cart is empty. Browse furniture and appliances and choose a rental plan.</p>
            <p>Monthly rates and indicative deposits are shown on each product page.</p>
            <Button asChild><Link href="/noida/rent">Continue renting <span aria-hidden="true">→</span></Link></Button>
          </div>
          <div className="storefront-cart-note">
            <h2>A little clarity, before you rent.</h2>
            <p>Send a rental enquiry to confirm pricing and delivery.</p>
            <Link href="/account/orders" className="text-link">My Account</Link>
          </div>
        </>
      ) : (
        <div className="two-column">
          <div className="panel cart-lines">
            {warning && warning.cart === cart && warning.pin === cataloguePin && warning.message && (
              <div className="notice" role="status">{warning.message} Your items are saved. <DeliveryLocationButton /></div>
            )}
            {hasHiddenPurchases && (
              <div className="notice">
                <p>Your saved cart contains older items outside the rental catalogue.</p>
                <Button variant="outline" disabled={busy} onClick={removeHiddenPurchases}>Keep rental items only</Button>
              </div>
            )}
            {cart.lines.map((line, index) => {
              if (!buyEnabled && line.mode !== "rent") return null;
              const product = products.get(line.productId);
              return (
                <article className="cart-line" key={line.productId + line.mode}>
                  <div className="cart-photo">
                    {product?.image ? (
                      <Image src={product.image} alt="" fill sizes="100px" />
                    ) : null}
                  </div>
                  <div>
                    <h3>
                      {product ? (
                        <Link
                          href={
                            "/noida/product/" +
                            product.slug +
                            "?mode=" +
                            line.mode +
                            (line.mode === "rent"
                              ? "&tenure=" + line.tenure
                              : "")
                          }
                        >
                          {product.name}
                        </Link>
                      ) : (
                        line.productId.replaceAll("-", " ")
                      )}
                    </h3>
                    <p>
                      {line.mode === "rent"
                        ? "Rent · " + line.tenure + " months"
                        : "Purchase"}{" "}
                      · {line.variantId}
                    </p>
                    {product && line.mode === "rent" && product.id.startsWith("odoo-live-") ? (
                      <p>Rental price confirmed by the LYOR team.</p>
                    ) : product ? (
                      <p>
                        {money(
                          line.mode === "rent"
                            ? product.id.startsWith("pilot-")
                              ? product.monthlyPaise
                              : rentalPrice(product, line.tenure)
                            : product.purchasePaise,
                        )}{" "}
                        {line.mode === "rent" ? " / month" : ""} · indicative
                      </p>
                    ) : (
                      <p>Listing unavailable. Remove it or try again.</p>
                    )}
                    {product?.available === false && <p role="status">Currently unavailable. Remove this item to continue.</p>}
                    {line.mode === "rent" ? (
                      <div className="cart-tenure">
                        <label htmlFor={`cart-tenure-${index}`}>
                          Rental tenure
                        </label>
                        <select
                          id={`cart-tenure-${index}`}
                          value={line.tenure}
                          disabled={busy}
                          onChange={(event) =>
                            void change(index, {
                              tenure: rentalTenure(event.target.value),
                            })
                          }
                        >
                          {rentalTenures.map((months) => (
                            <option value={months} key={months}>
                              {months} months
                            </option>
                          ))}
                        </select>
                      </div>
                    ) : null}
                    <button
                      className="remove-button"
                      disabled={busy}
                      onClick={() => change(index, { quantity: 0 })}
                    >
                      Remove item
                    </button>
                  </div>
                  <div className="quantity-block">
                    <div className="quantity">
                      <button
                        aria-label={"Decrease " + line.productId + " quantity"}
                        disabled={busy}
                        onClick={() =>
                          change(index, { quantity: line.quantity - 1 })
                        }
                      >
                        <Minus size={14} />
                      </button>
                      <span>{line.quantity}</span>
                      <button
                        aria-label={"Increase " + line.productId + " quantity"}
                        disabled={busy || line.quantity >= 10 || unavailable(line.productId)}
                        onClick={() =>
                          change(index, { quantity: line.quantity + 1 })
                        }
                      >
                        <Plus size={14} />
                      </button>
                    </div>
                  </div>
                </article>
              );
            })}
            <Link className="text-link inline-block mt-6" href="/noida/rent">
              Keep exploring
            </Link>
            {demoCheckoutEnabled && !odooRequest && !session ? (
              <div className="mt-8">
                <IdentityPicker customersOnly />
              </div>
            ) : null}
          </div>
          <aside className="panel sticky-summary">
            <h2>{odooRequest ? "Rental request" : "Rental enquiry"}</h2>
            {requestSent ? (
              <div role="status">
                <p>Your rental request was sent to the LYOR team. We’ll contact you to confirm pricing and delivery.</p>
                <p className="small-note">Reference {sentRequest.receiptId}</p>
              </div>
            ) : !canEnquire ? (
              <p className="small-note">Add available rentals and resolve any delivery availability issues before continuing.</p>
            ) : odooRequest ? (
              <form onSubmit={submitRentalRequest}>
                <p className="small-note">The LYOR team will confirm availability, pricing and delivery. There is no payment at this step.</p>
                <label htmlFor="rental-contact">Mobile number (+91)</label>
                <input id="rental-contact" name="phone" type="tel" autoComplete="tel-national" inputMode="numeric"
                  pattern="[6-9][0-9]{9}" maxLength={10} disabled={busy} required />
                <label htmlFor="rental-pin">Delivery PIN</label>
                <input id="rental-pin" name="pin" inputMode="numeric" autoComplete="postal-code"
                  pattern="[0-9]{6}" maxLength={6} defaultValue={cataloguePin || pin} disabled={busy} required />
                <Button className="mt-4 w-full" disabled={busy}>
                  {busy ? "Sending request…" : "Place rental request"}
                </Button>
              </form>
            ) : !session ? (
              <StorefrontAuth trigger={<Button type="button">Sign in to send rental enquiry</Button>} />
            ) : enquiryHref ? (
              <>
                <Button asChild><a href={enquiryHref}>Open rental enquiry email</a></Button>
                <p className="small-note">Review and send the draft from your email app. Sending an enquiry does not reserve stock.</p>
              </>
            ) : (
              <p className="small-note">{session.role === "customer" ? "Rental enquiry email is not configured yet." : "Sign in with a customer account to send an enquiry."}</p>
            )}
            {demoCheckoutEnabled && !odooRequest && <form onSubmit={submitQuote}>
              {deliveryCheckout ? (
                <>
                  <DeliveryLocationButton />
                  {!session ? (
                    <p>Choose a demo customer to continue.</p>
                  ) : !cataloguePin ? (
                    <p>Confirm your delivery PIN to see available windows.</p>
                  ) : (
                    <DeliveryWindowPicker
                      key={session.id + cataloguePin}
                      pin={cataloguePin}
                      selected={slotId}
                      disabled={busy}
                      onChange={(id) => {
                        setWindow({ scope, id });
                        storeQuote(null);
                        setError("");
                      }}
                    />
                  )}
                </>
              ) : (
                <>
                  <label htmlFor="cart-pin">Delivery PIN</label>
                  <input
                    id="cart-pin"
                    placeholder={pin || "Try 201304"}
                    inputMode="numeric"
                    pattern="[0-9]{6}"
                    maxLength={6}
                    value={input}
                    disabled={busy}
                    onChange={(e) => {
                      setInput(e.target.value);
                      storeQuote(null);
                    }}
                    required={!pin}
                  />
                </>
              )}
              <Button className="quote-button" disabled={busy || hasUnavailable || hasHiddenPurchases || (deliveryCheckout && !slotId)}>
                {busy ? "Checking your cart…" : "Get a server quote"}
              </Button>
            </form>}
            {error ? (
              <p role="alert" className="notice error-notice mt-4">
                {error}
              </p>
            ) : null}
            {demoCheckoutEnabled && !odooRequest && (validQuote ? (
              <div className="mt-6">
                <PriceSummary breakdown={validQuote.breakdown} buyEnabled={buyEnabled} />
                <p className="small-note">
                  Quote expires at{" "}
                  {new Date(validQuote.expiresAt).toLocaleTimeString("en-IN", {
                    hour: "2-digit",
                    minute: "2-digit",
                  })}
                </p>
                {session ? (
                  <Button asChild className="w-full mt-5">
                    <Link href="/checkout">Review demo checkout</Link>
                  </Button>
                ) : (
                  <p className="notice mt-4">
                    Select a demo identity, then request a new quote to
                    continue.
                  </p>
                )}
              </div>
            ) : (
              <p className="small-note">
                Your total will include demo delivery and tax. Quotes expire
                after 15 minutes and must be refreshed after cart changes.
              </p>
            ))}
          </aside>
        </div>
      )}
    </section>
  );
}
