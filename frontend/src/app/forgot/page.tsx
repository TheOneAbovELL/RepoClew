import type { Metadata } from "next";
import { Forgot } from "@/components/app/by-mail";

export const metadata: Metadata = { title: "New password", robots: { index: false } };
export default function Page() {
  return <Forgot />;
}
