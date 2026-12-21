"use server";

import { cookies } from "next/headers";

import { isLocale, LOCALE_COOKIE } from "@/i18n/locales";

export async function setLocale(form: FormData): Promise<void> {
  const locale = form.get("locale");
  if (!isLocale(locale)) return;
  const year = 365 * 24 * 60 * 60;
  (await cookies()).set(LOCALE_COOKIE, locale, { maxAge: year, path: "/", sameSite: "lax", httpOnly: true });
}
