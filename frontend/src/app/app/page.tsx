import { say } from "@/lib/say";
import type { Metadata } from "next";
import { DashboardPage } from "@/components/app/dashboard-page";

export const metadata: Metadata = { title: say("app.projects") };
export default function Page() {
  return <DashboardPage />;
}
