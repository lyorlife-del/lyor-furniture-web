"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { BrandedText, BrandLink } from "./brand-link";

const footerLinks = [
  [
    "Explore",
    [
      ["Furniture", "/noida/rent"],
      ["Appliances", "/noida/rent?category=appliances"],
      ["Shop by room", "/#rooms"],
      ["All rentals", "/noida/rent"],
    ],
  ],
  [
    "Rent with LYOR",
    [
      ["How it works", "/#how-renting-works"],
      ["Room bundles", "/bundles"],
      ["Your account", "/account/orders"],
      ["Contact", "/business"],
    ],
  ],
  [
    "The details",
    [
      ["Shipping & returns", "/policies"],
      ["Rental terms", "/policies"],
      ["Privacy", "/policies"],
      ["Business enquiries", "/business"],
    ],
  ],
] as const;

export function Footer() {
  const pathname = usePathname();
  if (["/wishlist", "/search", "/cart", "/account/orders"].includes(pathname))
    return (
      <footer className="section-wrap storefront-footer">
        <div>
          <BrandLink footer />
          <p>Furniture and everyday essentials, on rent.</p>
        </div>
        <Link href="/" className="editorial-button">
          Back to Home
        </Link>
      </footer>
    );
  return (
    <footer className="editorial-footer">
      <div className="editorial-wrap">
        <div className="editorial-footer-top">
          <h2>Make room for living.</h2>
          <Link href="/noida/rent" className="editorial-button">
            Explore rentals <span aria-hidden="true">↗</span>
          </Link>
        </div>
        <div className="editorial-footer-grid">
          <div>
            <BrandLink footer />
            <p>
              Furniture and everyday essentials, <br />
              for wherever life takes you.
            </p>
          </div>
          {footerLinks.map(([column, links]) => (
            <div key={column}>
              <h3>
                {column === "Rent with LYOR" ? (
                  <BrandedText>{column}</BrandedText>
                ) : (
                  column
                )}
              </h3>
              {links.map(([label, href]) => (
                <Link key={label} href={href}>
                  {label}
                </Link>
              ))}
            </div>
          ))}
        </div>
        <div className="editorial-footer-bottom">
          <BrandedText>© {new Date().getFullYear()} LYOR</BrandedText>
          <Link href="/admin">Staff demo</Link>
          <span>Thoughtful pieces. Everyday comfort.</span>
        </div>
      </div>
    </footer>
  );
}
