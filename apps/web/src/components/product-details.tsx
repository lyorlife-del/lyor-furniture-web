"use client";
import Image from "next/image";
import Link from "next/link";
import { useState } from "react";
import * as Dialog from "@radix-ui/react-dialog";
import { CheckCircle2, Minus, Plus, X } from "lucide-react";
import { Button } from "@lyor/ui";
import {
  categoryLabel,
  catalogueImageIsDynamic,
  money,
  rentalPrice,
  rentalTenures,
  type Product,
} from "@/lib/types";
import { errorMessage } from "@/lib/api";
import { useStore } from "./store-provider";
import { WishlistButton } from "./wishlist";
import { DeliveryLocationButton } from "./delivery-location-button";
import { ProductAvailabilityInterest } from "./product-availability-interest";
export function ProductDetails({
  product,
  initialMode,
  initialTenure = 6,
  selectedPin = "",
}: {
  product: Product;
  initialMode: "rent" | "buy";
  initialTenure?: 3 | 6 | 12;
  selectedPin?: string;
}) {
  const {
    cart,
    cartState,
    saveLines,
    notify,
    refreshCart,
    catalogueLocation,
    cataloguePin,
  } = useStore();
  const refreshing = catalogueLocation && cataloguePin !== selectedPin;
  const pilot = product.id.startsWith("pilot-");
  const fromOdoo = product.id.startsWith("odoo-live-");
  const catalogueActive = product.catalogueActive ?? product.available;
  const canBuy = product.purchasePaise > 0;
  const sourceTenure = rentalTenures.find(months => product.rentalTerm?.match(new RegExp(`^${months} months?$`, "i")));
  const [photoIndex, setPhotoIndex] = useState(0);
  const [mode, setMode] = useState(canBuy ? initialMode : "rent"),
    [tenure, setTenure] = useState(sourceTenure ?? initialTenure),
    [quantity, setQuantity] = useState(1),
    [variant, setVariant] = useState(product.variants[0]?.id ?? "standard"),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(""),
    [added, setAdded] = useState(false),
    [review, setReview] = useState(false);
  const variantsEnabled = !fromOdoo || (product.variantsEnabled ?? product.variants.length > 1);
  const selectedVariant = variantsEnabled
    ? product.variants.find((option) => option.id === variant) ?? product.variants[0]
    : undefined;
  const variantPhotos = selectedVariant?.images ?? [];
  const photos = [...new Set(variantPhotos.length ? variantPhotos : [product.image, ...product.images].filter(Boolean))];
  const photo = photos[photoIndex] ?? photos[0];
  const monthlyPaise = selectedVariant?.monthlyPaise ?? product.monthlyPaise;
  const depositPaise = selectedVariant?.depositPaise ?? product.depositPaise;
  const category = categoryLabel(product.category);
  const unitPrice =
    mode === "buy"
      ? product.purchasePaise
      : pilot || fromOdoo
        ? monthlyPaise
        : rentalPrice(
            {
              monthlyPaise:
                product.monthlyPaise +
                (selectedVariant?.monthlyDeltaPaise ?? 0),
            },
            tenure,
          );
  const canAdd =
    !busy && !refreshing && product.available && cartState.status === "ready"
      && (!fromOdoo || mode === "buy" || Boolean(sourceTenure && monthlyPaise > 0));
  const availability = fromOdoo
    ? catalogueActive ? "Available" : "Currently unavailable"
    : refreshing
    ? "Checking availability for your PIN…"
    : selectedPin
      ? product.available
        ? "Available in the demo catalogue for " + selectedPin
        : "Unavailable for PIN " + selectedPin
      : product.available
        ? "Available in the demo catalog"
        : pilot
          ? "Availability pending"
          : "Currently unavailable";

  async function add() {
    if (!canAdd) return;
    setBusy(true);
    setError("");
    setAdded(false);
    try {
      const lines = [...(cart?.lines ?? [])],
        index = lines.findIndex(
          (line) => line.productId === product.id && line.mode === mode,
        );
      const line = {
        productId: product.id,
        mode,
        quantity,
        variantId: selectedVariant?.id ?? product.variants[0]?.id ?? "standard",
        tenure,
      };
      if (index >= 0) {
        lines[index] = {
          ...line,
          quantity: Math.min(10, lines[index].quantity + quantity),
        };
      } else lines.push(line);
      await saveLines(lines);
      setReview(false);
      setAdded(true);
      notify(product.name + " added to your cart");
    } catch (error) {
      setError(errorMessage(error));
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="section-wrap page-space">
      <div className="breadcrumb">
        <Link href="/">Home</Link>
        <span>/</span>
        <Link href={"/noida/" + mode}>{mode === "rent" ? "Rent" : "Buy"}</Link>
        <span>/</span>
        <span>{product.name}</span>
      </div>
      <div className="product-detail">
        <div>
          <div className="detail-photo">
            {photo ? (
              <Dialog.Root>
                <Dialog.Trigger
                  className="detail-photo-trigger"
                  aria-label={`Zoom in on ${product.name}`}
                >
                  <Image
                    src={photo}
                    unoptimized={catalogueImageIsDynamic(photo)}
                    alt={product.name}
                    fill
                    priority
                    sizes="(max-width:800px) 100vw,55vw"
                  />
                  <span aria-hidden="true">Zoom image ↗</span>
                </Dialog.Trigger>
                <Dialog.Portal>
                  <Dialog.Overlay className="dialog-overlay" />
                  <Dialog.Content className="dialog-content detail-zoom-dialog">
                    <Dialog.Title>{product.name} · enlarged view</Dialog.Title>
                    <Dialog.Description>
                      Scroll the image area to see the details.
                    </Dialog.Description>
                    <Dialog.Close
                      className="dialog-close"
                      aria-label="Close zoom"
                    >
                      <X size={20} />
                    </Dialog.Close>
                    <div className="detail-zoom-viewport" tabIndex={0}>
                      <Image
                        src={photo}
                        unoptimized={catalogueImageIsDynamic(photo)}
                        alt={product.name}
                        width={1600}
                        height={1200}
                        sizes="(max-width:800px) 125vw, 1100px"
                      />
                    </div>
                  </Dialog.Content>
                </Dialog.Portal>
              </Dialog.Root>
            ) : (
              <span className="absolute inset-0 grid place-items-center text-sm text-neutral-600">
                Photo pending
              </span>
            )}
          </div>
          {photos.length > 1 ? (
            <div
              className="detail-thumbs"
              role="group"
              aria-label="Product photos"
            >
              {photos.map((image, index) => (
                <button
                  type="button"
                  key={image}
                  aria-pressed={index === photoIndex}
                  aria-label={`Show product photo ${index + 1}`}
                  onClick={() => setPhotoIndex(index)}
                >
                  <Image src={image} unoptimized={catalogueImageIsDynamic(image)} alt="" fill sizes="76px" />
                </button>
              ))}
            </div>
          ) : null}
          {photo ? (
            <p className="small-note">
              Reference photography · Product details are synthetic demo data
            </p>
          ) : null}
          <div className="detail-editorial-note">
            <h2>Make room for your everyday.</h2>
            <p>
              Choose your finish and rental term, then check your delivery area
              before requesting a quote.
            </p>
          </div>
        </div>
        <div className="detail-content" id="rental-options">
          <p className="eyebrow">{category}</p>
          <h1>{product.name}</h1>
          <p className="stock-label">{availability}</p>
          {canBuy ? (
            <div
              className="mode-switch"
              role="group"
              aria-label="Transaction mode"
            >
              <button
                className={mode === "rent" ? "active" : ""}
                aria-pressed={mode === "rent"}
                onClick={() => {
                  setMode("rent");
                  setAdded(false);
                }}
              >
                Rent this piece
              </button>
              <button
                className={mode === "buy" ? "active" : ""}
                aria-pressed={mode === "buy"}
                onClick={() => {
                  setMode("buy");
                  setAdded(false);
                }}
              >
                Make it yours
              </button>
            </div>
          ) : null}
          <div className="detail-price-card">
            <p className="eyebrow">
              {mode === "rent"
                ? "Monthly rental rate"
                : "Indicative purchase price"}
            </p>
            <p className="detail-price">
              {fromOdoo && unitPrice === 0 ? "Rate on request" : money(unitPrice)}
              {mode === "rent" && (!fromOdoo || unitPrice > 0) ? <small> / month</small> : null}
            </p>
          </div>
          {mode === "rent" && (!fromOdoo || monthlyPaise > 0) ? (
            <div className="detail-deposit">
              <span>Indicative refundable deposit</span>
              <strong>{money(depositPaise)}</strong>
            </div>
          ) : null}
          <p className="product-meta">
            {fromOdoo
              ? "Odoo catalogue. Send an enquiry for delivery and rental availability."
              : pilot
              ? "Pilot monthly rate before GST and logistics."
              : "Indicative demo price. Final charges come from a server quote in your cart."}
          </p>
          {selectedVariant ? (
            <div>
              <label htmlFor="variant">Finish / variant</label>
              <select id="variant" value={selectedVariant.id} onChange={(event) => {
                setVariant(event.target.value);
                setPhotoIndex(0);
                setAdded(false);
              }}>
                {product.variants.map((option) => <option key={option.id} value={option.id}>{option.name}</option>)}
              </select>
            </div>
          ) : null}
          {fromOdoo && !product.available ? (
            product.availabilityInterest ? (
              <ProductAvailabilityInterest key={product.id} slug={product.slug} deliveryUpdates={catalogueActive} />
            ) : (
              <p className="notice mt-4">Currently unavailable for this delivery location. <DeliveryLocationButton /></p>
            )
          ) : pilot && !product.available ? (
            <p className="notice mt-4">
              Rental availability is pending.{" "}
              <Link href="/business" className="text-link">
                Send an enquiry
              </Link>
            </p>
          ) : (
            <>
              <div className="field-row">
                <div>
                  <label htmlFor="quantity">Quantity</label>
                  <div className="detail-quantity">
                    <button
                      type="button"
                      aria-label="Decrease quantity"
                      disabled={busy || quantity === 1}
                      onClick={() => {
                        setQuantity(quantity - 1);
                        setAdded(false);
                      }}
                    >
                      <Minus size={14} />
                    </button>
                    <select
                      id="quantity"
                      value={quantity}
                      disabled={busy}
                      onChange={(e) => {
                        setQuantity(Number(e.target.value));
                        setAdded(false);
                      }}
                    >
                      {[1, 2, 3, 4, 5, 6, 7, 8, 9, 10].map((n) => (
                        <option key={n}>{n}</option>
                      ))}
                    </select>
                    <button
                      type="button"
                      aria-label="Increase quantity"
                      disabled={busy || quantity === 10}
                      onClick={() => {
                        setQuantity(quantity + 1);
                        setAdded(false);
                      }}
                    >
                      <Plus size={14} />
                    </button>
                  </div>
                </div>
              </div>
              {mode === "rent" ? (
                <fieldset className="detail-tenure" disabled={busy}>
                  <legend>Rental plan</legend>
                  <div>
                    {(fromOdoo ? (sourceTenure ? [sourceTenure] : []) : rentalTenures).map((months) => (
                      <label key={months}>
                        <input
                          type="radio"
                          name="rental-plan"
                          value={months}
                          checked={months === tenure}
                          onChange={() => {
                            setTenure(months);
                            setAdded(false);
                          }}
                        />
                        <span>{months} months</span>
                      </label>
                    ))}
                  </div>
                </fieldset>
              ) : null}
              <div className="detail-location">
                <span>Check delivery availability</span>
                <DeliveryLocationButton className="catalog-delivery" />
              </div>
              <div className="detail-actions">
                <Button
                  variant={mode === "rent" ? "outline" : "default"}
                  className="w-full"
                  disabled={!canAdd}
                  onClick={add}
                >
                  {busy
                    ? "Adding…"
                    : !product.available
                      ? "Currently unavailable"
                      : cartState.status === "loading"
                        ? "Loading cart…"
                        : "Add to cart"}
                </Button>
                {mode === "rent" ? (
                  <Dialog.Root
                    open={review}
                    onOpenChange={(next) => {
                      if (!busy) {
                        setReview(next);
                        setError("");
                      }
                    }}
                  >
                    <Dialog.Trigger asChild>
                      <Button className="w-full" disabled={!canAdd}>
                        Rent now
                      </Button>
                    </Dialog.Trigger>
                    <Dialog.Portal>
                      <Dialog.Overlay className="dialog-overlay" />
                      <Dialog.Content className="dialog-content detail-review-dialog">
                        <Dialog.Title>Review your rental</Dialog.Title>
                        <Dialog.Description>
                          Review your selection before adding it to your demo
                          cart.
                        </Dialog.Description>
                        <Dialog.Close
                          className="dialog-close"
                          aria-label="Close rental summary"
                          disabled={busy}
                        >
                          <X size={20} />
                        </Dialog.Close>
                        <div className="detail-review-product">
                          {photo ? (
                            <div>
                              <Image src={photo} unoptimized={catalogueImageIsDynamic(photo)} alt="" fill sizes="104px" />
                            </div>
                          ) : null}
                          <h3>{product.name}</h3>
                        </div>
                        <dl className="detail-review-totals">
                          <div>
                            <dt>Rental tenure</dt>
                            <dd>{tenure} months</dd>
                          </div>
                          <div>
                            <dt>Quantity</dt>
                            <dd>{quantity}</dd>
                          </div>
                          <div>
                            <dt>Indicative monthly total</dt>
                            <dd>{money(unitPrice * quantity)}</dd>
                          </div>
                          <div>
                            <dt>Indicative refundable deposit</dt>
                            <dd>{money(depositPaise * quantity)}</dd>
                          </div>
                        </dl>
                        <p className="detail-review-delivery">
                          {availability}. Your server quote confirms delivery
                          and final charges.
                        </p>
                        {error ? (
                          <p role="alert" className="notice error-notice">
                            {error}
                          </p>
                        ) : null}
                        <Button
                          className="w-full"
                          onClick={add}
                          disabled={!canAdd}
                        >
                          {busy ? "Adding…" : "Add selection to cart"}
                        </Button>
                        <Dialog.Close className="text-link" disabled={busy}>
                          Back to product
                        </Dialog.Close>
                      </Dialog.Content>
                    </Dialog.Portal>
                  </Dialog.Root>
                ) : null}
                <WishlistButton
                  href={`/noida/product/${product.slug}?mode=${mode}`}
                  name={product.name}
                  image={product.image}
                />
              </div>
              {product.available && cartState.status === "error" ? (
                <div className="mt-4">
                  <p role="alert">{cartState.message}</p>
                  <Button variant="outline" onClick={() => void refreshCart()}>
                    Retry cart
                  </Button>
                </div>
              ) : null}
              {error && !review ? (
                <p role="alert" className="notice error-notice mt-4">
                  {error}
                </p>
              ) : null}
              {added ? (
                <p className="detail-added-notice">
                  <CheckCircle2 size={16} aria-hidden="true" />
                  {mode === "rent"
                    ? "Added to your demo rental cart."
                    : "Added to your demo cart."}{" "}
                  Your order hasn’t been placed yet.
                </p>
              ) : null}
              <Link
                href="/cart"
                className={
                  added
                    ? "editorial-button editorial-outline detail-cart-link"
                    : "small-note text-link"
                }
              >
                View your cart and request a quote
              </Link>
              <p className="small-note">
                <CheckCircle2 size={16} /> Demo only · no payment collected
              </p>
            </>
          )}
        </div>
      </div>
      <div className="detail-information">
        <div>
          <h2>About this piece</h2>
          <p>{selectedVariant?.description || product.description}</p>
        </div>
        <div className="detail-specs">
          {product.components.length ? (
            <details open>
              <summary>What’s included</summary>
              <ul>
                {product.components.map((part) => (
                  <li key={part.productId}>
                    <Link
                      href={"/noida/product/" + part.productId}
                      className="text-link"
                    >
                      {part.productId.replaceAll("-", " ")} × {part.quantity}
                    </Link>
                  </li>
                ))}
              </ul>
              <p>
                Every required piece must be available before this bundle can be
                quoted.
              </p>
            </details>
          ) : null}
          <details open>
            <summary>Details & dimensions</summary>
            <dl>
              <dt>Material</dt>
              <dd>{product.material || "Pending"}</dd>
              <dt>Dimensions</dt>
              <dd>{selectedVariant?.dimensions || product.dimensions || "Pending"}</dd>
              <dt>Finish</dt>
              <dd>{product.color || "Pending"}</dd>
            </dl>
          </details>
        </div>
      </div>
      <section className="detail-terms">
        <h2>Care &amp; rental terms</h2>
        <div>
          <div>
            <h3>Looking after your rental</h3>
            <p>
              Confirm care instructions for the product and its finish before
              renting.
            </p>
          </div>
          <div>
            <h3>Before you confirm</h3>
            <p>
              Review the rental term, deposit, delivery eligibility and fees on
              your quote.
            </p>
            <Link href="/policies" className="text-link">
              Read the demo policy
            </Link>
          </div>
        </div>
      </section>
    </section>
  );
}
