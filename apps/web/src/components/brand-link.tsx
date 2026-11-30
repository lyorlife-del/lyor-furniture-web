import Image from "next/image";
import Link from "next/link";

export function BrandLink({ footer = false }: { footer?: boolean }) {
  return (
    <Link
      href="/"
      aria-label="LYOR home"
      className={footer ? "lyor-brand lyor-brand-footer" : "lyor-brand"}
    >
      <span className="lyor-brand-mark">
        <Image
          src="/images/lyor-brand.png"
          width={92}
          height={92}
          alt=""
          loading="eager"
        />
      </span>
      <span className="lyor-brand-name">
        <strong translate="no">LYOR</strong>
        <small>Home, at your pace</small>
      </span>
    </Link>
  );
}
