"use client";

import Image from "next/image";
import Link from "next/link";
import { ArrowUpRight, ChevronDown, ChevronRight, X } from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";
import { megaMenuCategories } from "./mega-menu-categories";

const nav = [
  ["Shop by Category", 0],
  ["Furniture", 1],
  ["Appliances", 4],
  ["Home Décor", 8],
  ["Rental Packages", 7],
] as const;

const catalogueTerms: Record<string, string> = {
  Sofas: "sofa",
  Beds: "bed",
  Mattresses: "mattress",
  Wardrobes: "wardrobe",
  Refrigerators: "refrigerator",
  "Dining Sets": "dining",
  "Washing Machines": "washer",
  "Air Conditioners": "air conditioner",
  "Study Desks": "desk",
};

function browse(category: string, title: string, group?: string) {
  if (category === "bundles" || (group?.endsWith(" Combos") && category))
    return "/bundles";
  const query = new URLSearchParams();
  if (category) query.set("category", category);
  if (group) query.set("q", catalogueTerms[group] ?? group);
  else if (!category) query.set("q", title);
  return "/noida/rent?" + query;
}

export function HomeNavigation({ showBuy = false }: { showBuy?: boolean }) {
  const menuId = useId();
  const [openMenu, setOpenMenu] = useState<number | null>(null);
  const [active, setActive] = useState(0);
  const navigation = useRef<HTMLElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const content = useRef<HTMLHeadingElement>(null);
  const { label, category, photo, groups, description, caption } =
    megaMenuCategories[active];

  useEffect(() => {
    if (openMenu === null) return;
    function dismiss(event: PointerEvent) {
      if (
        event.target instanceof Node &&
        !navigation.current?.contains(event.target)
      ) {
        setOpenMenu(null);
      }
    }
    document.addEventListener("pointerdown", dismiss);
    return () => document.removeEventListener("pointerdown", dismiss);
  }, [openMenu]);

  function closeAndRestoreFocus() {
    setOpenMenu(null);
    trigger.current?.focus();
  }

  return (
    <nav
      ref={navigation}
      aria-label="Main navigation"
      className="editorial-nav"
      onKeyDown={(event) => {
        if (event.key === "Escape" && openMenu !== null) {
          event.stopPropagation();
          closeAndRestoreFocus();
        }
      }}
      onBlur={(event) => {
        if (
          event.relatedTarget &&
          !event.currentTarget.contains(event.relatedTarget)
        ) {
          setOpenMenu(null);
        }
      }}
    >
      <div className="editorial-wrap editorial-nav-row">
        <Link href="/noida/rent" className="editorial-nav-rent">
          Rent Now
        </Link>
        {showBuy ? <Link href="/noida/buy">Buy</Link> : null}
        {nav.map(([name, index]) => (
          <button
            key={name}
            type="button"
            aria-controls={openMenu !== null ? menuId : undefined}
            aria-expanded={openMenu === index}
            onClick={(event) => {
              trigger.current = event.currentTarget;
              setOpenMenu(openMenu === index ? null : index);
              setActive(index);
            }}
          >
            {name} <ChevronDown size={13} aria-hidden="true" />
          </button>
        ))}
        <Link href="/noida/rent" className="editorial-all">
          Browse all rentals <span aria-hidden="true">↗</span>
        </Link>
      </div>
      {openMenu !== null ? (
        <div className="editorial-wrap editorial-mega" id={menuId}>
          <div
            className="editorial-mega-categories"
            aria-label="Rental categories"
          >
            <p className="editorial-kicker">Shop by category</p>
            {megaMenuCategories.map(({ label, icon }, index) => (
              <button
                type="button"
                key={icon}
                onMouseEnter={() => setActive(index)}
                onFocus={() => setActive(index)}
                onClick={() => {
                  setActive(index);
                  content.current?.focus();
                }}
                aria-pressed={active === index}
              >
                <Image
                  src={`/images/home/menu-${icon}-icon.svg`}
                  width={20}
                  height={20}
                  alt=""
                  unoptimized
                />
                <span>{label}</span>
                <ChevronRight size={16} aria-hidden="true" />
              </button>
            ))}
          </div>
          <section
            className="editorial-mega-links"
            aria-labelledby={menuId + "-heading"}
          >
            <div className="editorial-mega-heading">
              <div>
                <p className="editorial-kicker">Home, at your pace.</p>
                <h2 ref={content} tabIndex={-1} id={menuId + "-heading"}>
                  {label}
                </h2>
                <p className="editorial-mega-description">{description}</p>
              </div>
              <button
                type="button"
                className="editorial-mega-close"
                aria-label="Close category menu"
                onClick={closeAndRestoreFocus}
              >
                <X size={17} />
              </button>
            </div>
            <div className="editorial-mega-content">
              <ul>
                {groups.map(([group, detail], index) => (
                  <li key={group}>
                    <Link
                      href={browse(category, label, group)}
                      onClick={() => setOpenMenu(null)}
                    >
                      <span
                        className="editorial-mega-link-top"
                        aria-hidden="true"
                      >
                        <small>{String(index + 1).padStart(2, "0")}</small>
                        <ArrowUpRight size={18} />
                      </span>
                      <span>{group}</span>
                      <small>{detail}</small>
                    </Link>
                  </li>
                ))}
              </ul>
              <Link
                className="editorial-mega-guide"
                href={browse(category, label)}
                onClick={() => setOpenMenu(null)}
              >
                <span className="editorial-mega-photo">
                  <Image
                    src={`/images/home/${photo}`}
                    fill
                    sizes="(max-width: 760px) 90vw, 25vw"
                    alt=""
                    unoptimized={photo.endsWith(".svg")}
                  />
                </span>
                <strong>{caption}</strong>
                <span className="editorial-arrow-link">
                  View all {label.toLowerCase()}{" "}
                  <span aria-hidden="true">↗</span>
                </span>
              </Link>
            </div>
            <p className="editorial-mega-note">
              Availability and monthly rent depend on your pincode and selected
              tenure.
            </p>
          </section>
        </div>
      ) : null}
    </nav>
  );
}
