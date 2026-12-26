import { say } from "@/lib/say";
import { ButtonLink } from "@/components/ui/basic";
import { Logo } from "@/components/ui/logo";

export default function NotFound() {
  return <main className="mx-auto flex min-h-dvh max-w-md flex-col justify-center px-4"><Logo className="mb-10 self-start text-2xl" /><h1 className="text-[1.375rem] leading-tight font-semibold">{say("not-found.there-is-nothing-at-this-address")}</h1><p className="mt-2 text-muted">{say("not-found.the-page-may-have-moved-or")}</p><div className="mt-6 flex gap-2"><ButtonLink href="/app/" variant="primary">{say("not-found.go-to-projects")}</ButtonLink><ButtonLink href="/">{say("not-found.start-page")}</ButtonLink></div></main>;
}
