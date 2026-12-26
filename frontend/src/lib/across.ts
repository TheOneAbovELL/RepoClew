import { say } from "@/lib/say";
import type { LinkLevel } from "./types";

export const LINK_WORD: Record<string, string> = { api: "Request", package: "Package", event: "Event", data: say("across.stored-data"), type: "Type", config: "Setting", service: "Service" };
export const LINK_LEVEL: Record<LinkLevel, [string, string]> = { verified: ["verified", say("across.both-ends-are-proven-in-the")], strong: ["likely", say("across.one-end-was-worked-out-or")], possible: ["possible", say("across.something-fits-but-others-could-fit")] };
