import type { components } from "@lyor/api-contracts";
import type { components as FastApi } from "@lyor/api-contracts/fastapi";
export type Product = Omit<components["schemas"]["ProductResponse"], "variants"> & {
  availabilityInterest?: boolean | null;
  catalogueActive?: boolean | null;
  variantsEnabled?: boolean | null;
  rentalTerm?: string | null;
  variants: FastApi["schemas"]["VariantResponse"][];
};

export function catalogueImageIsDynamic(src: string) {
  return src.startsWith("/api/odoo-images/");
}

export function odooStartingRent(product: Product) {
  if (product.variantsEnabled === false) return product.monthlyPaise;
  const rates = product.variants.flatMap(({ monthlyPaise }) =>
    typeof monthlyPaise === "number" && monthlyPaise > 0 ? [monthlyPaise] : [],
  );
  return rates.length ? Math.min(...rates) : product.monthlyPaise;
}
export function canRequestRental(product: Product) {
  return product.id.startsWith("odoo-live-")
    ? (product.catalogueActive ?? product.available) && product.variants.length > 0
    : product.available;
}
export type Line = components["schemas"]["LineDto"];
export type Cart = Omit<components["schemas"]["CartResponse"], "products"> & {
  products: (components["schemas"]["CartResponse"]["products"][number] & { available?: boolean })[];
};
export type Breakdown = components["schemas"]["BreakdownResponse"];
export type Quote = components["schemas"]["QuoteResponse"] & { delivery?: FastApi["schemas"]["DeliveryContext"] };
export type DeliveryWindow = FastApi["schemas"]["Window"];
export type DeliveryReceipt = FastApi["schemas"]["Receipt"];
export type Order = components["schemas"]["OrderResponse"];
export type Session = { id: string; role: string; name: string } | null;
export const categories = [
  { id: "all", name: "Everything" },
  { id: "living", name: "Living room" },
  { id: "bedroom", name: "Bedroom" },
  { id: "study", name: "Work from home" },
  { id: "dining", name: "Dining" },
  { id: "appliances", name: "Appliances" },
  { id: "accessories", name: "Accessories" },
  { id: "storage", name: "Storage" },
  { id: "bundles", name: "Room bundles" },
];
export function categoryLabel(category: string, bundleLabel = "Room bundles") {
  if (category === "bundles") return bundleLabel;
  if (category === "uncategorized") return "Other";
  return categories.find((item) => item.id === category)?.name ?? category;
}
export function money(paise: number) {
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: paise % 100 ? 2 : 0,
  }).format(paise / 100);
}
export const rentalTenures = [3, 6, 12] as const;
export type RentalTenure = (typeof rentalTenures)[number];
export function rentalTenure(value: unknown): RentalTenure {
  return value === "3" ? 3 : value === "12" ? 12 : 6;
}
export function rentalPrice(
  product: Pick<Product, "monthlyPaise">,
  tenure: number,
) {
  return Math.round(
    (product.monthlyPaise * ({ 3: 110, 6: 100, 12: 90 }[tenure] ?? 100)) / 100,
  );
}
