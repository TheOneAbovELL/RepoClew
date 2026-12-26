import { say } from "@/lib/say";
import type { Metadata } from "next";
import { Verify } from "@/components/app/by-mail";

export const metadata: Metadata = { title: say("verify.confirm-your-address"), robots: { index: false } };
export default function Page() {
  return <Verify />;
}
