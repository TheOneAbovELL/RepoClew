import type { Metadata } from "next";
import { KeepInvitation } from "@/components/app/by-mail";

export const metadata: Metadata = { title: "Invitation", robots: { index: false } };
export default function Page() {
  return <KeepInvitation />;
}
