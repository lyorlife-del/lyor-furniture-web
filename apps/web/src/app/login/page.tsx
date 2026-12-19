import { redirect } from "next/navigation";
import { cookies } from "next/headers";
import { demoCookie, demoIdentity } from "@/lib/demo-session";
import { StorefrontAuth } from "@/components/storefront-auth";

export const metadata = { title: "Sign in" };

export default async function LoginPage({ searchParams }: {
  searchParams: Promise<{ next?: string }>;
}) {
  const { next } = await searchParams;
  const destination = next === "/cart" || next === "/checkout" ? next : "/account/orders";
  if (demoIdentity((await cookies()).get(demoCookie)?.value)) redirect(destination);

  return <StorefrontAuth backHref={destination === "/account/orders" ? "/noida/rent" : "/cart"} />;
}
