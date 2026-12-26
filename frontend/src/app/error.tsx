"use client";
import { say } from "@/lib/say";
import { Button, ButtonLink } from "@/components/ui/basic";

export default function ErrorPage({ reset }: { error: Error; reset: () => void }) {
  return <main role="alert" className="mx-auto flex min-h-[70dvh] max-w-md flex-col justify-center px-4"><h1 className="text-[1.75rem] leading-tight font-bold tracking-[-0.02em]">{say("error.this-page-stopped-working")}</h1><p className="mt-2 text-muted">{say("error.something-in-the-interface-failed-your")}</p><div className="mt-6 flex gap-2"><Button variant="primary" onClick={reset}>{say("error.try-again")}</Button><ButtonLink href="/app/">{say("error.go-to-projects")}</ButtonLink></div></main>;
}
