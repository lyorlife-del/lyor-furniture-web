import Image from "next/image";
import Link from "next/link";
import { catalogueImageIsDynamic } from "@/lib/types";
import { BrandedText } from "./brand-link";

export function StorefrontIntro({
  title,
  description,
  branded = false,
}: {
  title: string;
  description: string;
  branded?: boolean;
}) {
  return (
    <div className="storefront-intro">
      <nav className="breadcrumb" aria-label="Breadcrumb">
        <Link href="/">Home</Link>
        <span aria-hidden="true">/</span>
        <span aria-current="page">{title}</span>
      </nav>
      <h1>{branded ? <BrandedText>{title}</BrandedText> : title}</h1>
      <p>{description}</p>
    </div>
  );
}

export function StorefrontRow({
  name,
  image,
  caption,
  children,
}: {
  name: string;
  image?: string;
  caption?: string;
  children: React.ReactNode;
}) {
  return (
    <article className="storefront-row">
      {image ? (
        <div className="storefront-row-photo">
          <Image
            src={image}
            unoptimized={catalogueImageIsDynamic(image)}
            alt=""
            fill
            sizes="(max-width: 540px) 96px, 208px"
          />
        </div>
      ) : null}
      <div className="storefront-row-copy">
        {caption ? <p>{caption}</p> : null}
        <h2>{name}</h2>
      </div>
      <div className="storefront-row-actions">{children}</div>
    </article>
  );
}
