import type { Metadata } from "next";
import { Suspense } from "react";
import { AuthForm } from "@/components/app/auth-form";
import { AuthSide } from "@/components/app/auth-side";

export const metadata: Metadata = { title: "Sign in" };
export default function Page() {
  return <Suspense><AuthForm mode="login" side={<AuthSide />} /></Suspense>;
}
