import Image from "next/image";
import Link from "next/link";
import type { ReactNode } from "react";

function BrandMark() {
  return (
    <span className="lyor-brand-mark" aria-hidden="true">
      <Image
        src="/images/lyor-brand.png"
        width={92}
        height={92}
        alt=""
        loading="eager"
      />
    </span>
  );
}

export function BrandWordmark({ tagline = true }: { tagline?: boolean }) {
  return (
    <span className="lyor-wordmark">
      <BrandMark />
      <span className="lyor-brand-name">
        <strong translate="no">LYOR</strong>
        {tagline ? <small>Home, at your pace</small> : null}
      </span>
    </span>
  );
}

export function BrandedText({ children }: { children: ReactNode }) {
  return (
    <span className="lyor-branded-text">
      <BrandMark />
      <span>{children}</span>
    </span>
  );
}

export function BrandLink({ footer = false }: { footer?: boolean }) {
  return (
    <Link
      href="/"
      aria-label="LYOR home"
      className={footer ? "lyor-brand lyor-brand-footer" : "lyor-brand"}
    >
      <BrandWordmark />
    </Link>
  );
}
