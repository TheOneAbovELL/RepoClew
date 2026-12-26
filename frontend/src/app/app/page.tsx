import type { Metadata } from "next";
import { DashboardPage } from "@/components/app/dashboard-page";

export const metadata: Metadata = { title: "Projects" };
export default function Page() {
  return <DashboardPage />;
}
