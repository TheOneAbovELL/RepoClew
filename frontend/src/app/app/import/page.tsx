import { say } from "@/lib/say";
import type { Metadata } from "next";
import { ImportPage } from "@/components/app/import-page";

export const metadata: Metadata = { title: say("app-import.add-a-repository") };
export default function Page() {
  return <ImportPage />;
}
