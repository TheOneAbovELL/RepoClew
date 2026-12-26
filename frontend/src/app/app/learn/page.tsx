import { say } from "@/lib/say";
import type { Metadata } from "next";
import { LearnPage } from "@/components/app/learn-page";

export const metadata: Metadata = { title: say("app-learn.learn") };
export default function Page() {
  return <LearnPage />;
}
