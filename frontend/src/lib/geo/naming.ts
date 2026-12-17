import type { Locale } from "@/i18n/config";
import type { AnyRegionNode, LocalizedNames, RegionLevel } from "./types";

export function getRegionName(
  names: LocalizedNames | undefined | null,
  locale: Locale
): string {
  if (!names) return "";
  return names[locale] || names.en || names.te || "";
}

export function getSecondaryRegionName(
  names: LocalizedNames | undefined | null,
  locale: Locale
): string | null {
  if (!names) return null;
  if (locale !== "te" && names.te && names.te !== names.en) return names.te;
  if (locale !== "en" && names.en && names.en !== names[locale]) return names.en;
  return null;
}

export function extractLocalizedNamesFromProps(
  props: Record<string, unknown> | undefined
): LocalizedNames {
  const en = String(props?.nameEn || props?.name || "");
  const te = String(props?.nameTe || en);
  const hi = String(props?.nameHi || en);
  const ta = String(props?.nameTa || en);
  return { en, te, hi, ta };
}

export function getLevelOrder(level: RegionLevel): number {
  switch (level) {
    case "state":
      return 0;
    case "district":
      return 1;
    case "mandal":
      return 2;
    case "village":
      return 3;
  }
}

export function formatAncestryLine(
  chain: AnyRegionNode[],
  locale: Locale
): string {
  return chain.map((node) => getRegionName(node.name, locale)).join(" / ");
}
