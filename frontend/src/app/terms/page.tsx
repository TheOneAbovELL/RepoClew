import type { Metadata } from "next";
import { TextPage } from "@/components/landing/site";

export const metadata: Metadata = { title: "Terms" };
export default function Page() {
  return (
    <TextPage title="Terms">
      <blockquote>This is a template. The operator of this server must review it, add their name, and adapt it before other people use the server. It is not legal advice.</blockquote>
      <h2>The service</h2><p>This server runs RepoWeave, which reads source code and explains it. The operator of the server provides it to you and may limit, change or end access.</p>
      <h2>Your code</h2><p>Your code stays yours. Import only code that you are allowed to copy to this server. If you switch on AI for a repository, make sure you may share that code with the provider named there.</p>
      <h2>What explanations are worth</h2><p>Explanations come from reading source, not from running it. They can be incomplete or wrong, above all where a relationship is marked as inferred or a text was written by an AI model. Check the source before you rely on them for a change, a security decision or anything else that matters.</p>
      <h2>Fair use</h2><p>Do not use the server to attack it or others, to reach data of other accounts, or to store content that is against the law.</p>
      <h2>Liability</h2><p>The operator should state here which warranties and limits of liability apply.</p>
    </TextPage>
  );
}
