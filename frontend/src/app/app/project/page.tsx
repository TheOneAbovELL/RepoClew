import { say } from "@/lib/say";
import type { Metadata } from "next";
import { ProjectPage } from "@/components/app/project-page";

export const metadata: Metadata = { title: say("app-project.project") };
export default function Page() {
  return <ProjectPage />;
}
