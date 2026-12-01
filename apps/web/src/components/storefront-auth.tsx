"use client";

import * as Dialog from "@radix-ui/react-dialog";
import Image from "next/image";
import Link from "next/link";
import { CheckCircle2, X } from "lucide-react";
import { useId, useRef, useState, type ReactElement } from "react";
import { Button } from "@lyor/ui";
import { errorMessage } from "@/lib/api";
import { useStore } from "./store-provider";
import { BrandedText, BrandWordmark } from "./brand-link";

type Step = "sign-in" | "sign-up" | "otp" | "forgot" | "reset" | "done";

export function StorefrontAuth({ trigger }: { trigger: ReactElement }) {
  const { signIn } = useStore();
  const [open, setOpen] = useState(false);
  const [step, setStep] = useState<Step>("sign-in");
  const [contact, setContact] = useState("");
  const [name, setName] = useState("");
  const [password, setPassword] = useState("");
  const [confirmation, setConfirmation] = useState("");
  const [code, setCode] = useState("");
  const [feedback, setFeedback] = useState("");
  const [recovery, setRecovery] = useState(false);
  const [busy, setBusy] = useState(false);
  const title = useRef<HTMLHeadingElement>(null);
  const prefix = useId();
  const email = "aarav@example.test";
  const mobile = "+91 00000 00000";
  const signup = step === "sign-up";
  const signingIn = step === "sign-in";
  const heading = {
    "sign-in": feedback ? "Let’s try that again." : "Welcome back.",
    "sign-up": feedback ? "A few details to check." : "Make yourself at home.",
    otp: feedback ? "Check your code." : "Verify your identity.",
    forgot: "Forgot your password?",
    reset: "Choose a new password.",
    done: "Preview complete.",
  }[step];
  const description = {
    "sign-in":
      "Sign in to save your favourites and pick up where you left off.",
    "sign-up": (
      <>
        Preview creating a <BrandedText>LYOR</BrandedText> account to save your
        favourite pieces.
      </>
    ),
    otp: "Enter the six-digit sample code to continue.",
    forgot: "Preview verifying your email or mobile to reset a password.",
    reset: "Use the sample password in both fields to finish the preview.",
    done: "Your cart and saved pieces are right where you left them.",
  }[step];

  function changeStep(next: Step) {
    setFeedback("");
    setStep(next);
    title.current?.focus();
  }

  function changeOpen(next: boolean) {
    if (busy) return;
    setOpen(next);
    if (next) {
      changeStep("sign-in");
      setContact("");
      setName("");
      setPassword("");
      setConfirmation("");
      setCode("");
      setRecovery(false);
    }
  }

  async function selectDemo() {
    setBusy(true);
    setFeedback("");
    try {
      await signIn("demo-customer-a");
      setOpen(false);
    } catch (error) {
      setFeedback(errorMessage(error));
    } finally {
      setBusy(false);
    }
  }

  function startCode(forRecovery: boolean) {
    if (!contact) setContact(email);
    setRecovery(forRecovery);
    setCode("");
    changeStep("otp");
  }

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    switch (step) {
      case "sign-in":
        if (contact && password) await selectDemo();
        else setFeedback("Select the sample contact and password to continue.");
        break;
      case "sign-up":
        if (name && contact && password) changeStep("done");
        else
          setFeedback(
            "Select a sample name, contact and password to continue.",
          );
        break;
      case "forgot":
        if (contact) startCode(true);
        else setFeedback("Select a sample email or mobile number.");
        break;
      case "otp":
        if (code !== "123456")
          setFeedback("Enter 123456 to try the sample code.");
        else if (recovery) {
          setPassword("");
          setConfirmation("");
          changeStep("reset");
        } else await selectDemo();
        break;
      case "reset":
        if (password && confirmation === password) changeStep("done");
        else setFeedback("Use the sample password in both fields.");
        break;
    }
  }

  function sampleField(
    label: string,
    field: string,
    value: string,
    placeholder: string,
    fill: () => void,
    secret = false,
  ) {
    const id = prefix + field;
    return (
      <div className="storefront-auth-field">
        <label htmlFor={id}>{label}</label>
        <input
          id={id}
          type={secret ? "password" : "text"}
          autoComplete="off"
          placeholder={placeholder}
          value={value}
          readOnly
          onClick={fill}
          onKeyDown={(event) => {
            if (event.key === " " || event.key === "Enter") {
              event.preventDefault();
              fill();
            }
          }}
        />
      </div>
    );
  }

  return (
    <Dialog.Root open={open} onOpenChange={changeOpen}>
      <Dialog.Trigger asChild>{trigger}</Dialog.Trigger>
      <Dialog.Portal>
        <Dialog.Overlay className="storefront-auth-overlay" />
        <Dialog.Content
          className="storefront-auth"
          onOpenAutoFocus={(event) => {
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
                disabled={busy}
              >
                <X size={20} />
              </Dialog.Close>
            </div>
            <div className="storefront-auth-body" data-step={step}>
              <Dialog.Title ref={title} tabIndex={-1}>
                {busy ? "Just a moment." : heading}
              </Dialog.Title>
              <Dialog.Description>
                {busy
                  ? "Checking your demo session and keeping your shopping selections in place."
                  : description}
              </Dialog.Description>
              {feedback ? (
                <p role="alert" className="notice error-notice">
                  {feedback}
                </p>
              ) : null}
              {busy ? (
                <p className="storefront-auth-success" aria-live="polite">
                  Checking your details…
                </p>
              ) : step === "done" ? (
                <>
                  <p className="storefront-auth-success">
                    <CheckCircle2 size={18} /> No account or password was
                    changed.
                  </p>
                  <Dialog.Close asChild>
                    <Button className="w-full">Continue shopping</Button>
                  </Dialog.Close>
                  <button
                    className="storefront-auth-link"
                    type="button"
                    onClick={() => changeStep("sign-in")}
                  >
                    Back to sign in
                  </button>
                </>
              ) : (
                <form onSubmit={submit} aria-busy={busy}>
                  {signup
                    ? sampleField(
                        "Full name",
                        "name",
                        name,
                        "Your full name",
                        () => setName("Aarav Demo"),
                      )
                    : null}
                  {signingIn || signup || step === "forgot" ? (
                    <>
                      {sampleField(
                        "Email or mobile number",
                        "contact",
                        contact,
                        "Email or mobile number",
                        () => setContact(email),
                      )}
                      {!signup ? (
                        <button
                          className="storefront-auth-link"
                          type="button"
                          onClick={() =>
                            setContact(contact === mobile ? email : mobile)
                          }
                        >
                          {contact === mobile
                            ? "Use a sample email address instead"
                            : "Use a sample mobile number instead"}
                        </button>
                      ) : null}
                    </>
                  ) : null}
                  {signingIn || signup || step === "reset"
                    ? sampleField(
                        step === "reset"
                          ? "New password"
                          : signup
                            ? "Password · 8+ characters"
                            : "Password",
                        "password",
                        password,
                        "Enter your password",
                        () => setPassword("LyorSample8!"),
                        true,
                      )
                    : null}
                  {step === "reset"
                    ? sampleField(
                        "Confirm new password",
                        "confirmation",
                        confirmation,
                        "Re-enter your new password",
                        () => setConfirmation("LyorSample8!"),
                        true,
                      )
                    : null}
                  {signingIn ? (
                    <button
                      className="storefront-auth-link"
                      type="button"
                      onClick={() => changeStep("forgot")}
                    >
                      Forgot password?
                    </button>
                  ) : null}
                  {step === "otp" ? (
                    <div className="storefront-auth-field">
                      <p>Sample contact · {contact}</p>
                      <label htmlFor={prefix + "code"}>One-time code</label>
                      <input
                        id={prefix + "code"}
                        value={code}
                        className="storefront-auth-code"
                        inputMode="numeric"
                        maxLength={6}
                        onChange={(event) =>
                          setCode(event.target.value.replace(/\D/g, ""))
                        }
                        aria-describedby={prefix + "hint"}
                      />
                      <p id={prefix + "hint"}>
                        Use 123456 in this preview. No message is sent.
                      </p>
                    </div>
                  ) : null}
                  {signup ? (
                    <p>
                      Read <BrandedText>LYOR’s</BrandedText>{" "}
                      <Link
                        className="text-link"
                        href="/policies"
                        onClick={() => changeOpen(false)}
                      >
                        demo terms and privacy policy
                      </Link>
                      .
                    </p>
                  ) : null}
                  <Button className="w-full" disabled={busy}>
                    {busy
                      ? "Checking your details…"
                      : signingIn
                        ? "Sign in"
                        : signup
                          ? "Create account"
                          : step === "otp"
                            ? "Verify code"
                            : step === "forgot"
                              ? "Send recovery OTP"
                              : "Reset password"}
                  </Button>
                  {step === "otp" ? (
                    <button
                      className="storefront-auth-link"
                      type="button"
                      onClick={() => startCode(recovery)}
                    >
                      Reset sample code
                    </button>
                  ) : null}
                  {signingIn ? (
                    <>
                      <Button
                        className="w-full"
                        variant="outline"
                        type="button"
                        disabled={busy}
                        onClick={() => startCode(false)}
                      >
                        Use OTP instead
                      </Button>
                      <button
                        className="storefront-auth-link"
                        type="button"
                        disabled={busy}
                        onClick={() => changeStep("sign-up")}
                      >
                        <BrandedText>
                          New to LYOR? Create new account
                        </BrandedText>
                      </button>
                      <button
                        className="storefront-auth-link"
                        type="button"
                        disabled={busy}
                        onClick={() => void selectDemo()}
                      >
                        Continue with demo account
                      </button>
                    </>
                  ) : signup ? (
                    <button
                      className="storefront-auth-link"
                      type="button"
                      onClick={() => changeStep("sign-in")}
                    >
                      Already have an account? Sign in
                    </button>
                  ) : (
                    <button
                      className="storefront-auth-link"
                      type="button"
                      disabled={busy}
                      onClick={() =>
                        changeStep(
                          step === "otp" && recovery ? "forgot" : "sign-in",
                        )
                      }
                    >
                      {step === "otp"
                        ? "Change email or mobile"
                        : "Back to sign in"}
                    </button>
                  )}
                </form>
              )}
            </div>
            <p className="storefront-auth-disclosure">
              Interactive demo. Select fields to use sample details.{" "}
              <BrandedText>LYOR</BrandedText> uses a local demo identity.
              Account registration, OTP delivery and password recovery require a
              configured provider.
            </p>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
