import { say } from "@/lib/say";
import type { Metadata } from "next";
import { Join } from "@/components/app/members";

export const metadata: Metadata = { title: say("app-join.invitation") };
export default function Page() {
  return <Join />;
}
