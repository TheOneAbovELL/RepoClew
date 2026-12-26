import { say } from "@/lib/say";
import type { Metadata } from "next";
import { SettingsPage } from "@/components/app/settings-page";

export const metadata: Metadata = { title: say("app-settings.settings") };
export default function Page() {
  return <SettingsPage />;
}
