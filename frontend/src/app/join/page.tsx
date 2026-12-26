import { say } from "@/lib/say";
import type { Metadata } from "next";
import { KeepInvitation } from "@/components/app/by-mail";

export const metadata: Metadata = { title: say("join.invitation"), robots: { index: false } };
export default function Page() {
  return <KeepInvitation />;
}
