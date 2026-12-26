import type { Metadata } from "next";
import { ComparePage } from "@/components/app/compare-page";

export const metadata: Metadata = { title: "Compare versions" };
export default function Page() {
  return <ComparePage />;
}
