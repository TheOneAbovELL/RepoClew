import type { Metadata } from "next";
import { LearnPage } from "@/components/app/learn-page";

export const metadata: Metadata = { title: "Learn" };
export default function Page() {
  return <LearnPage />;
}
