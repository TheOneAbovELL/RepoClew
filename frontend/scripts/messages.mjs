// The texts of the interface are in src/messages/en.json. For another language:
//   node scripts/messages.mjs new de      makes src/messages/de.json with every name and an empty text, and keeps what is there
//   node scripts/messages.mjs check de    says what is missing, gone or has other gaps ({0}) than the English text
//   REPOCLEW_LANGUAGE=de npm run build    builds the interface in it; what is missing stays English
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";

const dir = join(import.meta.dirname, "..", "src", "messages"), [what, language] = process.argv.slice(2), file = join(dir, `${language}.json`);
if (!["new", "check"].includes(what) || !/^[a-z]{2}(-[A-Z]{2})?$/.test(language ?? "") || language === "en") { console.error("Usage: node scripts/messages.mjs new|check LANGUAGE"); process.exit(2); }
const read = (f) => JSON.parse(readFileSync(f, "utf8")), en = read(join(dir, "en.json")), have = existsSync(file) ? read(file) : {};
const gaps = (s) => [...new Set(s.replace(/\{\{|\}\}/g, "").match(/\{\d+\}/g) ?? [])].sort().join();
if (what === "new") {
  writeFileSync(file, JSON.stringify(Object.fromEntries(Object.keys(en).map((k) => [k, have[k] ?? ""])), null, 1) + "\n");
  console.log(`${file}: ${Object.keys(en).filter((k) => !have[k]).length} of ${Object.keys(en).length} texts to translate`);
} else {
  const missing = Object.keys(en).filter((k) => !have[k]), gone = Object.keys(have).filter((k) => !(k in en)), wrong = Object.keys(en).filter((k) => have[k] && gaps(have[k]) !== gaps(en[k]));
  console.log(`Missing: ${missing.length}. No longer used: ${gone.length}. Other gaps than in English: ${wrong.length}`);
  for (const k of wrong) console.log(`  ${k}\n    en: ${en[k]}\n    ${language}: ${have[k]}`);
  process.exitCode = wrong.length || gone.length ? 1 : 0;
}
