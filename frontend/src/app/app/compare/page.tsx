import { say } from "@/lib/say";
import type { Metadata } from "next";
import { ComparePage } from "@/components/app/compare-page";

export const metadata: Metadata = { title: say("app-compare.compare-versions") };
export default function Page() {
  return <ComparePage />;
}
