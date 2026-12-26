import type { Metadata } from "next";
import { Join } from "@/components/app/members";

export const metadata: Metadata = { title: "Invitation" };
export default function Page() {
  return <Join />;
}
