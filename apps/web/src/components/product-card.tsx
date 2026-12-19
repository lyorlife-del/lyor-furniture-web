import Link from "next/link";
import Image from "next/image";
import { Button } from "@lyor/ui";
import {
  categoryLabel,
  canRequestRental,
  money,
  catalogueImageIsDynamic,
  odooStartingRent,
  rentalPrice,
  type Product,
  type RentalTenure,
} from "@/lib/types";
import { WishlistButton } from "./wishlist";
export function ProductCard({
  product,
  mode = "rent",
  tenure = 6,
}: {
  product: Product;
  mode?: "rent" | "buy";
  tenure?: RentalTenure;
}) {
  const pilot = product.id.startsWith("pilot-");
  const fromOdoo = product.id.startsWith("odoo-live-");
  const catalogueActive = product.catalogueActive ?? product.available;
  const canChooseRental = mode === "rent" && canRequestRental(product);
  const href = `/noida/product/${product.slug}?mode=${mode}`;
  const target =
    mode === "rent" && tenure !== 6 ? `${href}&tenure=${tenure}` : href;
  const price =
    mode === "buy"
      ? product.purchasePaise
      : fromOdoo ? odooStartingRent(product)
      : pilot
        ? product.monthlyPaise
        : rentalPrice(product, tenure);
  return (
    <article className="product-card">
      <div className="product-card-media">
        <Link href={target} className="product-image" aria-label={product.name}>
          {product.image ? (
            <Image
              src={product.image}
              unoptimized={catalogueImageIsDynamic(product.image)}
              alt={product.name}
              fill
              sizes="(max-width: 640px) 85vw, (max-width: 1000px) 45vw, 25vw"
            />
          ) : (
            <span className="absolute inset-0 grid place-items-center text-sm text-neutral-600">
              Photo pending
            </span>
          )}
          <span className="product-badge">
            {fromOdoo ? (catalogueActive ? "Available" : "Currently unavailable")
              : !product.available
              ? pilot
                ? "Availability pending"
                : "Currently unavailable"
              : product.category === "bundles"
                ? "Better together"
                : product.featured
                  ? "A considered favourite"
                  : "Made for everyday"}
          </span>
        </Link>
        <WishlistButton href={href} name={product.name} image={product.image} />
      </div>
      <div className="product-info">
        <p className="eyebrow">
          {product.category === "bundles"
            ? "Room bundle"
            : product.material.split(" · ")[0] ||
              categoryLabel(product.category, "Room bundle")}
        </p>
        <Link href={target}>
          <h3>{product.name}</h3>
        </Link>
        <p className="product-price">
          {fromOdoo && price === 0 ? "Rate on request" : money(price)}
          {mode === "rent" && (!fromOdoo || price > 0) ? <span> / month</span> : null}
        </p>
        <p className="product-meta">
          {mode === "rent"
            ? fromOdoo
              ? (catalogueActive ? "Odoo catalogue" : "Odoo catalogue · Currently unavailable")
              : pilot
              ? "Pilot rate · before GST and logistics"
              : `Sample rate · ${tenure}-month plan`
            : fromOdoo ? "Sale price" : "Sample purchase price"}
        </p>
        <Button asChild className="product-card-cta">
          <Link href={canChooseRental ? target + "#rental-options" : product.availabilityInterest ? target + "#availability-interest" : target}>
            {canChooseRental ? (fromOdoo ? "Choose rental options" : "Check availability") : product.availabilityInterest
              ? (catalogueActive ? "Check delivery availability" : "Notify me when available")
              : "View details"}{" "}
            <span aria-hidden="true">→</span>
          </Link>
        </Button>
      </div>
    </article>
  );
}
