import { StorefrontIntro } from "@/components/storefront-pages";
import { WishlistItems } from "@/components/wishlist";

export const metadata = { title: "Your wishlist" };

export default function WishlistPage() {
  return (
    <section className="section-wrap storefront-page">
      <StorefrontIntro
        title="Your wishlist"
        description="Keep the pieces you love close. Your wishlist is saved on this device."
      />
      <WishlistItems />
    </section>
  );
}
