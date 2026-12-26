import { say } from "@/lib/say";
import type { Metadata } from "next";
import { OverviewPage } from "@/components/app/overview-page";

export const metadata: Metadata = { title: say("app-repo.overview") };
export default function Page() {
  return <OverviewPage />;
}
