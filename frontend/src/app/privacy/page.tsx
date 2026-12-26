import type { Metadata } from "next";
import { TextPage } from "@/components/landing/site";

export const metadata: Metadata = { title: "Privacy" };
export default function Page() {
  return (
    <TextPage title="Privacy">
      <blockquote>This is a template that describes how the software behaves. The operator of this server must review it, add their name and contact details, and adapt it to the law that applies to them.</blockquote>
      <h2>Who is responsible</h2><p>RepoWeave is self-hosted. The person or organisation that runs this server decides about your data. The makers of the software do not receive it.</p>
      <h2>What is stored</h2><ul><li>Your email address, your name if you give one, and a hash of your password.</li><li>Sessions: browser description and times. The server also keeps a security log of events such as signing in, importing and deleting.</li><li>The source files you import, without those that are left out, and the index made from them.</li><li>Your conversations, notes, documents, lesson progress and preferences.</li><li>Counts of requests and AI tokens.</li><li>A GitHub token, encrypted, if you connect GitHub.</li></ul>
      <h2>What leaves the server</h2><ul><li>Nothing goes to an AI provider unless the operator has set one up and you switch it on for a repository. Then the selected code, related passages, names of files, your questions and a short summary of the repository are sent when you ask for something.</li><li>GitHub is contacted when you import from it or connect it.</li><li>If the operator has set up error reporting, technical error reports may be sent to that service.</li></ul>
      <h2>Cookies</h2><p>One cookie keeps you signed in. Your browser also remembers appearance, level and open files in its own storage. There is no tracking or advertising.</p>
      <h2>Deleting</h2><p>Deleting a repository, a project or your account removes the stored source and everything made from it. Backups made by the operator, and entries in the security log, may last longer.</p>
    </TextPage>
  );
}
