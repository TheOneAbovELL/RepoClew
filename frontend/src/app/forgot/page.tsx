import { say } from "@/lib/say";
import type { Metadata } from "next";
import { Forgot } from "@/components/app/by-mail";

export const metadata: Metadata = { title: say("forgot.new-password"), robots: { index: false } };
export default function Page() {
  return <Forgot />;
}
