"use client";
import { say } from "@/lib/say";
export default function GlobalError({ reset }: { error: Error; reset: () => void }) {
  return <html lang="en"><body style={{ fontFamily: "system-ui, sans-serif", padding: "20vh 1.5rem", maxWidth: "28rem", margin: "0 auto" }}><h1>{say("global-error.repoclew-stopped-working")}</h1><p>{say("global-error.your-data-on-the-server-is")}</p><button type="button" onClick={reset}>{say("global-error.try-again")}</button></body></html>;
}
