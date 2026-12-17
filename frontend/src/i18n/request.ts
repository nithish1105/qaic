import { cookies, headers } from "next/headers";
import { getRequestConfig } from "next-intl/server";
import { DEFAULT_LOCALE, isValidLocale, LOCALE_COOKIE, type Locale } from "./config";

function resolveAcceptLanguage(headerValue: string | null): Locale {
  if (!headerValue) return DEFAULT_LOCALE;
  const parts = headerValue.split(",").map((part) => part.trim().split(";")[0]?.toLowerCase());
  for (const tag of parts) {
    if (!tag) continue;
    const base = tag.split("-")[0];
    if (isValidLocale(base)) return base;
  }
  return DEFAULT_LOCALE;
}

export default getRequestConfig(async () => {
  const cookieStore = await cookies();
  const headerStore = await headers();

  const cookieLocale = cookieStore.get(LOCALE_COOKIE)?.value;
  const locale: Locale = isValidLocale(cookieLocale)
    ? cookieLocale
    : resolveAcceptLanguage(headerStore.get("accept-language"));

  const messages = (await import(`../../messages/${locale}.json`)).default;

  return {
    locale,
    messages,
  };
});
