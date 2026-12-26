import type { LinkLevel } from "./types";

export const LINK_WORD: Record<string, string> = { api: "Request", package: "Package", event: "Event", data: "Stored data", type: "Type", config: "Setting", service: "Service" };
export const LINK_LEVEL: Record<LinkLevel, [string, string]> = { verified: ["verified", "Both ends are proven in the code, and only one partner fits"], strong: ["likely", "One end was worked out, or the address has unknown parts"], possible: ["possible", "Something fits, but others could fit as well"] };
