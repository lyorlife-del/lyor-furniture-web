"use client";

import * as Dialog from "@radix-ui/react-dialog";
import Image from "next/image";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { X } from "lucide-react";
import { useId, useRef, useState, type ReactElement } from "react";
import { Button } from "@lyor/ui";
import { BrandedText, BrandWordmark } from "./brand-link";

type Props = { trigger: ReactElement; backHref?: never } | { trigger?: never; backHref: string };

export function StorefrontAuth({ trigger, backHref }: Props) {
  const router = useRouter();
  const [open, setOpen] = useState(!trigger);
  const [feedback, setFeedback] = useState("");
  const title = useRef<HTMLHeadingElement>(null);
  const phoneId = useId();

  function changeOpen(next: boolean) {
    setFeedback("");
    setOpen(next);
    if (!next && backHref) router.replace(backHref);
  }

  return (
    <Dialog.Root open={open} onOpenChange={changeOpen}>
      {trigger && <Dialog.Trigger asChild>{trigger}</Dialog.Trigger>}
      <Dialog.Portal>
        <Dialog.Overlay className="storefront-auth-overlay" />
        <Dialog.Content
          className="storefront-auth"
          onOpenAutoFocus={event => {
            event.preventDefault();
            title.current?.focus();
          }}
        >
          <aside className="storefront-auth-editorial" aria-hidden="true">
            <Image
              src="/images/home/hero-living.png"
              className="storefront-auth-editorial-photo"
              alt=""
              fill
              sizes="320px"
            />
            <div>
              <BrandWordmark />
            </div>
            <div>
              <p>A home for every chapter.</p>
              <span>
                A few good pieces.
                <br />A simpler way to live.
              </span>
            </div>
            <small>Furniture &amp; everyday essentials, on rent.</small>
          </aside>
          <div className="storefront-auth-main">
            <div className="storefront-auth-header">
              <BrandedText>Your LYOR account</BrandedText>
              <BrandWordmark tagline={false} />
              <Dialog.Close
                className="storefront-auth-close"
                aria-label="Close authentication"
              >
                <X size={20} />
              </Dialog.Close>
            </div>
            <div className="storefront-auth-body" data-step="sign-in">
              <Dialog.Title ref={title} tabIndex={-1}>Welcome back.</Dialog.Title>
              <Dialog.Description>
                Sign in to save your favourites and pick up where you left off.
              </Dialog.Description>
              <form onSubmit={event => {
                event.preventDefault();
                setFeedback("SMS sign-in is not available yet. Your cart stays saved on this device.");
              }}>
                <div className="storefront-auth-field">
                  <label htmlFor={phoneId}>Mobile number (+91)</label>
                  <input
                    id={phoneId}
                    type="tel"
                    autoComplete="tel-national"
                    inputMode="numeric"
                    pattern="[6-9][0-9]{9}"
                    title="Enter a 10-digit Indian mobile number"
                    placeholder="Enter your mobile number"
                    maxLength={10}
                    required
                    onChange={() => setFeedback("")}
                  />
                </div>
                <Button className="w-full" type="submit">Send OTP</Button>
                {feedback && <p role="status" className="notice">{feedback}</p>}
                {backHref && (
                  <Link href={backHref} className="storefront-auth-link">
                    {backHref === "/cart" ? "Back to cart" : "Continue browsing"}
                  </Link>
                )}
              </form>
            </div>
            <p className="storefront-auth-disclosure">SMS verification is coming soon.</p>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
