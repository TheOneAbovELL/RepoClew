import { say } from "@/lib/say";
import type { Metadata } from "next";
import { TextPage } from "@/components/landing/site";

export const metadata: Metadata = { title: say("terms.terms") };
export default function Page() {
  return (
    <TextPage title={say("terms.terms")}>
      <blockquote>{say("terms.this-is-a-template-the-operator")}</blockquote>
      <h2>{say("terms.the-service")}</h2><p>{say("terms.this-server-runs-repoclew-which-reads")}</p>
      <h2>{say("terms.your-code")}</h2><p>{say("terms.your-code-stays-yours-import-only")}</p>
      <h2>{say("terms.what-explanations-are-worth")}</h2><p>{say("terms.explanations-come-from-reading-source-not")}</p>
      <h2>{say("terms.fair-use")}</h2><p>{say("terms.do-not-use-the-server-to")}</p>
      <h2>{say("terms.liability")}</h2><p>{say("terms.the-operator-should-state-here-which")}</p>
    </TextPage>
  );
}
