import type { Metadata } from "next";
import { cookies } from "next/headers";
import { Header } from "@/components/header";
import { Footer } from "@/components/footer";
import { StoreProvider } from "@/components/store-provider";
import { locationCatalogueEnabled, readCatalogPreference } from "@/lib/catalog-location";
import { demoCookie, demoEnabled, demoIdentity } from "@/lib/demo-session";
import { rentalEnquiryRecipient, storefrontBuyEnabled } from "@/lib/storefront-config";
import "./globals.css";
import "./editorial-home.css";
import "./marketplace.css";
import "./storefront-navigation.css";
export const metadata: Metadata = {
  title: {
    default: "LYOR Furniture — Make room for life",
    template: "%s | LYOR Furniture",
  },
  description:
    "Thoughtful furniture for the way you live. Explore LYOR rentals and room bundles.",
  robots: { index: false, follow: false },
};
export default async function RootLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  const session = demoIdentity((await cookies()).get(demoCookie)?.value);
  return (
    <html lang="en">
      <body>
        <a href="#main-content" className="skip-link">
          Skip to content
        </a>
        <StoreProvider
          initialSession={session}
          buyEnabled={storefrontBuyEnabled()}
          enquiryEmail={rentalEnquiryRecipient()}
          demoCheckoutEnabled={demoEnabled()}
          catalogueLocation={locationCatalogueEnabled()}
          deliveryCheckout={locationCatalogueEnabled() && process.env.LOCATION_CHECKOUT_ENABLED === "true"}
          deliveryAdmin={process.env.LOCATION_ADMIN_ENABLED === "true"}
          initialPreference={await readCatalogPreference().catch(() => null)}
        >
          <Header
            currentLocation={process.env.LOCATION_DETECTION_ENABLED === "true"}
            coverageInterest={process.env.LOCATION_INTEREST_ENABLED === "true"}
            databaseServiceability={
              process.env.LOCATION_SERVICEABILITY_ENABLED === "true"
            }
          />
          <main id="main-content">{children}</main>
          <Footer />
        </StoreProvider>
      </body>
    </html>
  );
}
