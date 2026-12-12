import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ProductDetails } from "../src/components/product-details";
import { ProductCard } from "../src/components/product-card";
import type { Product } from "../src/lib/types";

vi.mock("../src/components/store-provider", () => ({
  useStore: () => ({ cartState: { status: "ready" } }),
}));
vi.mock("../src/components/wishlist", () => ({ WishlistButton: () => null }));

const templatePhoto = "/api/odoo-images/odoo-live-42/template";
const variantPhoto = "/api/odoo-images/odoo-live-42/variant";
const product: Product = {
  id: "odoo-live-42", slug: "odoo-live-42", name: "Dining table", category: "dining",
  description: "", image: templatePhoto, images: [templatePhoto], material: "", dimensions: "", color: "",
  monthlyPaise: 120000, purchasePaise: 0, depositPaise: 0, available: false, cities: ["noida"],
  variants: [{ id: "1", name: "Brown", monthlyDeltaPaise: 0, images: [variantPhoto] }],
  components: [], featured: false, demo: true, availabilityInterest: true, variantsEnabled: true,
};

describe("Odoo product details", () => {
  it("shows the variant selector with one option and hides its photos when variants are switched off", () => {
    const { rerender } = render(<ProductDetails product={product} initialMode="rent" />);
    expect(screen.getByRole("combobox", { name: "Finish / variant" })).toHaveValue("1");
    expect(screen.getByRole("img", { name: "Dining table" })).toHaveAttribute("src", variantPhoto);

    rerender(<ProductDetails product={{ ...product, variantsEnabled: false }} initialMode="rent" />);
    expect(screen.queryByRole("combobox", { name: "Finish / variant" })).not.toBeInTheDocument();
    expect(screen.getByRole("img", { name: "Dining table" })).toHaveAttribute("src", templatePhoto);
  });

  it("shows the catalogue status on a product card independently of checkout stock", () => {
    const { rerender } = render(<ProductCard product={{ ...product, catalogueActive: true }} />);
    expect(screen.getByText("Available", { exact: true })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /check delivery availability/i })).toBeInTheDocument();

    rerender(<ProductCard product={{ ...product, catalogueActive: false }} />);
    expect(screen.getByText("Currently unavailable", { exact: true })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /notify me when available/i })).toBeInTheDocument();
  });

  it("offers a delivery enquiry on active products before checkout stock is available", () => {
    render(<ProductDetails product={{ ...product, catalogueActive: true }} initialMode="rent" />);
    expect(screen.getByText("Available", { exact: true })).toBeInTheDocument();
    expect(screen.getByText("Check delivery availability", { exact: true })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /add to cart/i })).not.toBeInTheDocument();
  });
});
