"use client";

import Image from "next/image";
import Link from "next/link";
import { useId, useRef, useState } from "react";

const suggestions = [
  ["Sofas", "category=living"],
  ["Beds", "category=bedroom"],
  ["Wardrobes", "category=storage"],
  ["Dining sets", "category=dining"],
  ["Appliances", "category=appliances"],
  ["Lounge sofa", "q=sofa"],
  ["Queen storage bed", "q=queen+bed"],
  ["All rentals", ""],
] as const;

export function StoreSearch({ mode = "rent" }: { mode?: "rent" | "buy" }) {
  const [open, setOpen] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const panelId = useId();
  function close() {
    input.current?.focus();
    setOpen(false);
  }
  return (
    <form
      action="/search"
      className="editorial-search storefront-search"
      role="search"
      onSubmit={() => setOpen(false)}
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget)) setOpen(false);
      }}
      onKeyDown={(event) => {
        if (event.key !== "Escape" || !open) return;
        event.preventDefault();
        close();
      }}
    >
      {mode === "buy" ? <input type="hidden" name="mode" value="buy" /> : null}
      <button
        type="submit"
        aria-label="Search furniture"
        onClick={(event) => {
          if (input.current?.value.trim()) return;
          event.preventDefault();
          input.current?.focus();
          setOpen(true);
        }}
      >
        <Image
          src="/images/home/nav-search.svg"
          width={22}
          height={22}
          alt=""
          unoptimized
        />
      </button>
      <input
        ref={input}
        name="q"
        aria-label="Search furniture, appliances and more"
        placeholder="Search products and categories"
        autoComplete="off"
        maxLength={80}
        aria-controls={open ? panelId : undefined}
        onFocus={() => setOpen(true)}
        onClick={() => setOpen(true)}
        onChange={() => setOpen(true)}
      />
      {open ? (
        <section
          id={panelId}
          className="storefront-search-panel"
          aria-label="Search suggestions"
        >
          <div className="search-panel-heading">
            <h2>Search products &amp; categories</h2>
            <button type="button" onClick={close}>
              Close
            </button>
          </div>
          <p>Choose a suggested search to view matching rentals.</p>
          <ul>
            {suggestions.map(([label, query]) => (
              <li key={label}>
                <Link
                  href={
                    query || mode === "buy"
                      ? "/search?" +
                        [query, mode === "buy" ? "mode=buy" : ""]
                          .filter(Boolean)
                          .join("&")
                      : "/search"
                  }
                  onClick={() => setOpen(false)}
                >
                  {label}
                  <span aria-hidden="true">→</span>
                </Link>
              </li>
            ))}
          </ul>
        </section>
      ) : null}
    </form>
  );
}
