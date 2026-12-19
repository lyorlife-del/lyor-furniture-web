"use client";

import Image from "next/image";
import Link from "next/link";
import { Button } from "@lyor/ui";
import { useSyncExternalStore } from "react";
import { useStore } from "./store-provider";
import { StorefrontRow } from "./storefront-pages";

const media = "/images/home/";
type Favorite = { href: string; name: string; image?: string };
const wishlistKey = "lyor-home-wishlist-v1";
const wishlistEvent = "lyor-home-wishlist";

function subscribe(callback: () => void) {
  window.addEventListener("storage", callback);
  window.addEventListener(wishlistEvent, callback);
  return () => {
    window.removeEventListener("storage", callback);
    window.removeEventListener(wishlistEvent, callback);
  };
}

function wishlistSnapshot() {
  try {
    return localStorage.getItem(wishlistKey) ?? "[]";
  } catch {
    return "[]";
  }
}

function readWishlist(snapshot: string): Favorite[] {
  try {
    const parsed: unknown = JSON.parse(snapshot);
    return Array.isArray(parsed)
      ? parsed.flatMap((item) => {
          if (
            typeof item?.href !== "string" ||
            !/^\/[\w-]+\/product\/[\w-]+(?:\?mode=(?:rent|buy))?$/.test(
              item.href,
            ) ||
            typeof item.name !== "string"
          )
            return [];
          const image =
            typeof item.image === "string" &&
            /^\/images\/[\w.-]+(?:\/[\w.-]+)*$/.test(item.image)
              ? item.image
              : undefined;
          return [{ href: item.href, name: item.name, image }];
        })
      : [];
  } catch {
    return [];
  }
}

function useWishlist() {
  const snapshot = useSyncExternalStore(
    subscribe,
    wishlistSnapshot,
    () => null,
  );
  return snapshot === null ? null : readWishlist(snapshot);
}

function useToggleFavorite() {
  const { notify } = useStore();
  return (favorite: Favorite) => {
    const items = readWishlist(wishlistSnapshot());
    const updated = items.some((item) => item.href === favorite.href)
      ? items.filter((item) => item.href !== favorite.href)
      : [...items, favorite];
    try {
      localStorage.setItem(wishlistKey, JSON.stringify(updated));
      window.dispatchEvent(new Event(wishlistEvent));
    } catch {
      notify("Your browser could not save the wishlist.");
    }
  };
}

export function WishlistButton({
  href,
  name,
  image,
  text = false,
}: Favorite & { text?: boolean }) {
  const saved = useWishlist()?.some((item) => item.href === href) ?? false;
  const toggle = useToggleFavorite();
  if (text)
    return (
      <Button
        variant="outline"
        type="button"
        aria-label={saved ? `Remove ${name} from wishlist` : `Save ${name}`}
        aria-pressed={saved}
        onClick={() => toggle({ href, name, image })}
      >
        {saved ? "Remove from wishlist" : "Save to wishlist"}
      </Button>
    );
  return (
    <button
      type="button"
      className="editorial-save"
      aria-label={saved ? `Remove ${name} from wishlist` : `Save ${name}`}
      aria-pressed={saved}
      onClick={() => toggle({ href, name, image })}
    >
      <Image
        src={media + "nav-heart.svg"}
        width={18}
        height={18}
        alt=""
        unoptimized
      />
    </button>
  );
}

export function WishlistLink() {
  const items = useWishlist();
  return (
    <Link
      href="/wishlist"
      aria-label="Wishlist"
      className="editorial-header-icon"
    >
      <span className="editorial-cart-image">
        <Image
          src={media + "nav-heart.svg"}
          width={20}
          height={20}
          alt=""
          unoptimized
        />
        <small>{items?.length ?? 0}</small>
      </span>
      <span>Wishlist</span>
    </Link>
  );
}

export function WishlistItems() {
  const items = useWishlist();
  if (items === null) return <p role="status">Loading saved items…</p>;
  return (
    <>
      {items.length ? (
        <div className="storefront-rows">
          {items.map((item) => (
            <StorefrontRow
              key={item.href}
              name={item.name}
              image={item.image}
              caption="Saved on this device"
            >
              <Button asChild>
                <Link href={item.href}>
                  View item <span aria-hidden="true">→</span>
                </Link>
              </Button>
              <WishlistButton {...item} text />
            </StorefrontRow>
          ))}
        </div>
      ) : (
        <div className="storefront-empty wishlist-empty">
          <h2>A little inspiration, saved for later.</h2>
          <p>Tap the heart on an item to add it to your wishlist.</p>
          <Button asChild>
            <Link href="/noida/rent">Explore rentals</Link>
          </Button>
        </div>
      )}
      <p className="storefront-count" role="status">
        Saved items <strong>{items.length}</strong>
      </p>
    </>
  );
}
