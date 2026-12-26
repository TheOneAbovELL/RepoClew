import type { Metadata } from "next";
import { ProjectPage } from "@/components/app/project-page";

export const metadata: Metadata = { title: "Project" };
export default function Page() {
  return <ProjectPage />;
}
