import type { Metadata } from "next";
import { ImportPage } from "@/components/app/import-page";

export const metadata: Metadata = { title: "Add a repository" };
export default function Page() {
  return <ImportPage />;
}
