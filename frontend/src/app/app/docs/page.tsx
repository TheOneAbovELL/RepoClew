import type { Metadata } from "next";
import { DocsPage } from "@/components/app/docs-page";

export const metadata: Metadata = { title: "Documents" };
export default function Page() {
  return <DocsPage />;
}
