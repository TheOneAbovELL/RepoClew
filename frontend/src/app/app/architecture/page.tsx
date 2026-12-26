import { say } from "@/lib/say";
import type { Metadata } from "next";
import { ArchitecturePage } from "@/components/graph/architecture-page";

export const metadata: Metadata = { title: say("app-architecture.architecture") };
export default function Page() {
  return <ArchitecturePage />;
}
