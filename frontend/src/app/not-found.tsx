import { say } from "@/lib/say";
import { ButtonLink } from "@/components/ui/basic";
import { LooseEnd } from "@/components/ui/basic";
import { Logo } from "@/components/ui/logo";

export default function NotFound() {
  return <main className="mx-auto flex min-h-dvh max-w-md flex-col justify-center px-4"><Logo className="mb-10 h-7 self-start" /><LooseEnd className="mb-4" /><h1 className="text-[1.75rem] leading-tight font-bold tracking-[-0.02em]">{say("not-found.there-is-nothing-at-this-address")}</h1><p className="mt-2 text-muted">{say("not-found.the-page-may-have-moved-or")}</p><div className="mt-6 flex gap-2"><ButtonLink href="/app/" variant="primary">{say("not-found.go-to-projects")}</ButtonLink><ButtonLink href="/">{say("not-found.start-page")}</ButtonLink></div></main>;
}
