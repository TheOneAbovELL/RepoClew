import { say } from "@/lib/say";
import type { Metadata } from "next";
import { Reset } from "@/components/app/by-mail";

export const metadata: Metadata = { title: say("reset.new-password"), robots: { index: false } };
export default function Page() {
  return <Reset />;
}
