import { say } from "@/lib/say";
import type { Metadata } from "next";
import { TextPage } from "@/components/landing/site";

export const metadata: Metadata = { title: say("privacy.privacy") };
export default function Page() {
  return (
    <TextPage title={say("privacy.privacy")}>
      <blockquote>{say("privacy.this-is-a-template-that-describes")}</blockquote>
      <h2>{say("privacy.who-is-responsible")}</h2><p>{say("privacy.repoclew-is-self-hosted-the-person")}</p>
      <h2>{say("privacy.what-is-stored")}</h2><ul><li>{say("privacy.your-email-address-your-name-if")}</li><li>{say("privacy.sessions-browser-description-and-times-the")}</li><li>{say("privacy.the-source-files-you-import-without")}</li><li>{say("privacy.your-conversations-notes-documents-lesson-progre")}</li><li>{say("privacy.counts-of-requests-and-ai-tokens")}</li><li>{say("privacy.a-github-token-encrypted-if-you")}</li></ul>
      <h2>{say("privacy.what-leaves-the-server")}</h2><ul><li>{say("privacy.nothing-goes-to-an-ai-provider")}</li><li>{say("privacy.github-is-contacted-when-you-import")}</li><li>{say("privacy.if-the-operator-has-set-up")}</li></ul>
      <h2>{say("privacy.cookies")}</h2><p>{say("privacy.one-cookie-keeps-you-signed-in")}</p>
      <h2>{say("privacy.deleting")}</h2><p>{say("privacy.deleting-a-repository-a-project-or")}</p>
    </TextPage>
  );
}
