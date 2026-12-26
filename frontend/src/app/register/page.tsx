import { say } from "@/lib/say";
import type { Metadata } from "next";
import { Suspense } from "react";
import { AuthForm } from "@/components/app/auth-form";
import { AuthSide } from "@/components/app/auth-side";

export const metadata: Metadata = { title: say("register.create-an-account") };
export default function Page() {
  return <Suspense><AuthForm mode="register" side={<AuthSide />} /></Suspense>;
}
