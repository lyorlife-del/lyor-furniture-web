import Link from "next/link";
import { Button } from "@lyor/ui";
import { StorefrontIntro, StorefrontRow } from "@/components/storefront-pages";
import { WishlistButton } from "@/components/wishlist";
import { serverApi } from "@/lib/server-api";
import { storefrontBuyEnabled } from "@/lib/storefront-config";
import { readCatalogLocation } from "@/lib/catalog-location";
import {
  categories,
  categoryLabel,
  money,
  odooStartingRent,
  type Product,
} from "@/lib/types";

export const metadata = { title: "Search furniture" };

export default async function SearchPage({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const search = await searchParams;
  const q =
    typeof search.q === "string"
      ? Array.from(search.q.trim()).slice(0, 80).join("")
      : "";
  const category = categories.find(
    (item) => item.id !== "all" && item.id === search.category,
  );
  const mode = storefrontBuyEnabled() && search.mode === "buy" ? "buy" : "rent";
  const page = Math.min(
    1000,
    Math.max(1, Math.trunc(Number(search.page)) || 1),
  );
  const filters = new URLSearchParams();
  if (q) filters.set("q", q);
  if (category) filters.set("category", category.id);
  if (mode === "buy") filters.set("mode", mode);
  function pageLink(next: number) {
    const params = new URLSearchParams(filters);
    params.set("page", String(next));
    return "/search?" + params;
  }

  let results:
    { items: Product[]; total: number; pageSize: number } | undefined;
  let city = "noida";
  try {
    const location = await readCatalogLocation();
    city = location?.zone?.cityId ?? city;
    const query = new URLSearchParams(filters);
    query.set("city", "noida");
    query.set("mode", mode);
    query.set("page", String(page));
    if (location) query.set("deliveryPin", location.pincode);
    results = await serverApi("catalog?" + query);
  } catch {
    // Service failures should not look like an empty result.
  }
  const catalogue = `/${city}/${mode}`;
  return (
    <section className="section-wrap storefront-page">
      <StorefrontIntro
        title={
          q
            ? `Search results for “${q}”`
            : (category?.name ??
              (mode === "buy" ? "All furniture" : "All rentals"))
        }
        description={
          mode === "rent"
            ? "Explore products and categories, then choose a tenure on the product page."
            : "Explore furniture available to buy."
        }
      />
      {!results ? (
        <div className="notice error-notice" role="alert">
          <h2>Search is temporarily unavailable.</h2>
          <Link className="text-link" href={pageLink(page)}>
            Try again
          </Link>
        </div>
      ) : !results.items.length ? (
        <div className="storefront-empty">
          <h2>No matching {mode === "rent" ? "rentals" : "products"}.</h2>
          <p>Try a different search or browse the collection.</p>
          <Button asChild>
            <Link href={catalogue}>Browse the collection</Link>
          </Button>
        </div>
      ) : (
        <div className="storefront-rows">
          {results.items.map((product) => {
            const href = `/noida/product/${product.slug}?mode=${mode}`;
            const group = categoryLabel(product.category);
            const price = money(
              mode === "rent" ? odooStartingRent(product) : product.purchasePaise,
            );
            return (
              <StorefrontRow
                key={product.id}
                name={product.name}
                image={product.image}
                caption={group}
              >
                <p className="search-result-price">
                  {price}
                  {mode === "rent" ? " / month" : ""}
                </p>
                <Button asChild>
                  <Link href={href}>
                    {mode === "rent" ? "View rental" : "View product"}{" "}
                    <span aria-hidden="true">→</span>
                  </Link>
                </Button>
                <WishlistButton
                  href={href}
                  name={product.name}
                  image={product.image}
                  text
                />
              </StorefrontRow>
            );
          })}
        </div>
      )}
      {results && (page > 1 || results.total > results.pageSize) ? (
        <nav className="pagination" aria-label="Search results pages">
          {page > 1 ? (
            <Link href={pageLink(page - 1)} className="text-link">
              Previous
            </Link>
          ) : null}
          <span>Page {page}</span>
          {page < 1000 && page * results.pageSize < results.total ? (
            <Link href={pageLink(page + 1)} className="text-link">
              Next
            </Link>
          ) : null}
        </nav>
      ) : null}
    </section>
  );
}
