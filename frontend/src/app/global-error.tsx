"use client";
export default function GlobalError({ reset }: { error: Error; reset: () => void }) {
  return <html lang="en"><body style={{ fontFamily: "system-ui, sans-serif", padding: "20vh 1.5rem", maxWidth: "28rem", margin: "0 auto" }}><h1>RepoWeave stopped working</h1><p>Your data on the server is not affected.</p><button type="button" onClick={reset}>Try again</button></body></html>;
}
