import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ProductDetails } from "../src/components/product-details";
import { ProductCard } from "../src/components/product-card";
import type { Product } from "../src/lib/types";

const saveLines = vi.fn();
vi.mock("../src/components/store-provider", () => ({
  useStore: () => ({ cartState: { status: "ready", cart: { lines: [] } }, saveLines }),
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
    expect(screen.getByRole("link", { name: /choose rental options/i })).toHaveAttribute("href", expect.stringContaining("#rental-options"));

    rerender(<ProductCard product={{ ...product, catalogueActive: false }} />);
    expect(screen.getByText("Currently unavailable", { exact: true })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /notify me when available/i })).toBeInTheDocument();
  });

  it("accepts active rentals with no stock, price or fixed term and leaves inactive products unavailable", () => {
    const current = { ...product, monthlyPaise: 0, catalogueActive: true };
    const { rerender } = render(<ProductDetails product={current} initialMode="rent" />);
    expect(screen.getByText("Available", { exact: true })).toBeInTheDocument();
    expect(screen.getByText("Rate on request")).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: "6 months" })).toBeChecked();
    expect(screen.getByRole("button", { name: /add to cart/i })).toBeEnabled();

    rerender(<ProductDetails product={{ ...current, catalogueActive: false }} initialMode="rent" />);
    expect(screen.queryByRole("button", { name: /add to cart/i })).not.toBeInTheDocument();
  });

  it("shows confirmation only after saving and returns focus to Add to Cart on dismiss", async () => {
    const active = { ...product, catalogueActive: true };
    saveLines.mockRejectedValueOnce(new Error("Cart save failed"));
    render(<ProductDetails product={active} initialMode="rent" />);
    const addButton = screen.getByRole("button", { name: "Add to Cart" });

    fireEvent.click(addButton);
    await expect(screen.findByRole("alert")).resolves.toHaveTextContent("Cart save failed");
    expect(screen.queryByRole("button", { name: "Dismiss cart confirmation" })).not.toBeInTheDocument();

    saveLines.mockResolvedValueOnce(undefined);
    fireEvent.click(addButton);
    const dismiss = await screen.findByRole("button", { name: "Dismiss cart confirmation" });
    expect(screen.getByRole("status")).toHaveTextContent(/Added to your rental cart/);

    fireEvent.click(dismiss);
    await waitFor(() => {
      expect(screen.queryByRole("button", { name: "Dismiss cart confirmation" })).not.toBeInTheDocument();
    });
    expect(addButton).toHaveFocus();
  });
});
