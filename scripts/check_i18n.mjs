#!/usr/bin/env node
/**
 * Q-WATER AP i18n Completeness & Untranslated-Key Guard
 *
 * Exits with code 1 if any locale (te, hi, ta):
 *  - is missing keys present in en.json
 *  - has extra keys missing in en.json
 *  - contains empty string values
 *  - leaves non-exempt strings untranslated (identical to English)
 *  - mismatches interpolation placeholders like {count} or {role}
 */
import fs from "node:fs";
import path from "node:path";

const MESSAGES_DIR = path.resolve(process.cwd(), "frontend/messages");
const LOCALES = ["en", "te", "hi", "ta"];

const ALLOWED_IDENTICAL_KEYS = new Set([
  "nav.brand",
  "story.problem.metricHeadValue",
  "story.problem.metricTailValue",
  "story.intelligence.stages.qubo.label",
  "story.intelligence.stages.qaoa.label",
  "story.challenges.items.capacity.code",
  "story.challenges.items.equity.code",
  "story.challenges.items.reserves.code",
  "story.challenges.items.phenology.code",
  "story.challenges.items.interbasin.code",
  "story.challenges.items.feasibility.code",
  "stats.items.budget.unit",
  "stats.items.equity.unit",
  "footer.copyright",
]);

function flatten(obj, prefix = "") {
  const out = {};
  for (const [k, v] of Object.entries(obj)) {
    const key = prefix ? `${prefix}.${k}` : k;
    if (v && typeof v === "object" && !Array.isArray(v)) {
      Object.assign(out, flatten(v, key));
    } else if (Array.isArray(v)) {
      v.forEach((item, idx) => {
        if (item && typeof item === "object") {
          Object.assign(out, flatten(item, `${key}[${idx}]`));
        } else {
          out[`${key}[${idx}]`] = item;
        }
      });
    } else {
      out[key] = v;
    }
  }
  return out;
}

function extractPlaceholders(str) {
  if (typeof str !== "string") return [];
  const matches = str.match(/\{[a-zA-Z0-9_]+\}/g) || [];
  return [...new Set(matches)].sort();
}

const byLocale = {};
for (const loc of LOCALES) {
  const filePath = path.join(MESSAGES_DIR, `${loc}.json`);
  byLocale[loc] = flatten(JSON.parse(fs.readFileSync(filePath, "utf8")));
}

const enFlat = byLocale.en;
const enKeys = Object.keys(enFlat);
let errors = 0;

for (const loc of LOCALES) {
  const flat = byLocale[loc];
  for (const k of enKeys) {
    if (!(k in flat)) {
      console.error(`[i18n][${loc}] Missing key: ${k}`);
      errors += 1;
      continue;
    }
    const val = flat[k];
    if (typeof val === "string" && val.trim() === "") {
      console.error(`[i18n][${loc}] Empty value: ${k}`);
      errors += 1;
      continue;
    }
    if (loc !== "en") {
      if (typeof val === "string" && typeof enFlat[k] === "string") {
        if (val === enFlat[k] && !ALLOWED_IDENTICAL_KEYS.has(k)) {
          console.error(`[i18n][${loc}] Untranslated (identical to EN): ${k}`);
          errors += 1;
        }
        const expectedVars = extractPlaceholders(enFlat[k]);
        const actualVars = extractPlaceholders(val);
        if (JSON.stringify(expectedVars) !== JSON.stringify(actualVars)) {
          console.error(
            `[i18n][${loc}] Placeholder mismatch on ${k}: expected ${expectedVars.join(",")}, got ${actualVars.join(",")}`
          );
          errors += 1;
        }
      }
    }
  }
  for (const k of Object.keys(flat)) {
    if (!(k in enFlat)) {
      console.error(`[i18n][${loc}] Extra key not in en.json: ${k}`);
      errors += 1;
    }
  }
}

if (errors > 0) {
  console.error(`\nFAILED: ${errors} i18n check error(s) found.`);
  process.exit(1);
}
console.log(`PASS: All ${LOCALES.length} locales verified (${enKeys.length} keys each, 0 missing/empty/untranslated).`);
