import { say } from "@/lib/say";
import type { Metadata } from "next";
import { WorkspacePage } from "@/components/workspace/workspace-page";

export const metadata: Metadata = { title: say("app-workspace.workspace") };
export default function Page() {
  return <WorkspacePage />;
}
