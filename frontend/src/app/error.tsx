"use client";
import { Button, ButtonLink } from "@/components/ui/basic";

export default function ErrorPage({ reset }: { error: Error; reset: () => void }) {
  return <main role="alert" className="mx-auto flex min-h-[70dvh] max-w-md flex-col justify-center px-4"><h1 className="text-[1.75rem] leading-tight font-bold tracking-[-0.02em]">This page stopped working</h1><p className="mt-2 text-muted">Something in the interface failed. Your data on the server is not affected.</p><div className="mt-6 flex gap-2"><Button variant="primary" onClick={reset}>Try again</Button><ButtonLink href="/app/">Go to projects</ButtonLink></div></main>;
}
