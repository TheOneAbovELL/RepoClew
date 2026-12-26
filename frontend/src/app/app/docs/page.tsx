import { say } from "@/lib/say";
import type { Metadata } from "next";
import { DocsPage } from "@/components/app/docs-page";

export const metadata: Metadata = { title: say("app-docs.documents") };
export default function Page() {
  return <DocsPage />;
}
