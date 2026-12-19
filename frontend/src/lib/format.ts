// Dates and amounts as the API sends them (ISO strings, decimal strings), written for the reader.
const tag = (locale: string) => (locale === "de" ? "de-DE" : "en-GB");

export function formatDate(iso: string, locale: string): string {
  const date = new Date(`${iso}T00:00:00Z`);
  if (Number.isNaN(date.getTime())) return iso;
  return new Intl.DateTimeFormat(tag(locale), { dateStyle: "medium", timeZone: "UTC" }).format(date);
}

export function formatDateTime(iso: string, locale: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  const options = { dateStyle: "medium", timeStyle: "short", timeZone: "Europe/Berlin" } as const;
  return new Intl.DateTimeFormat(tag(locale), options).format(date);
}

export function formatMoney(amount: string, currency: string | null | undefined, locale: string): string {
  // The string is formatted as it is, so no amount is ever rounded through a floating point number.
  const value = amount as Intl.StringNumericLiteral;
  if (currency && /^[A-Z]{3}$/.test(currency)) {
    return new Intl.NumberFormat(tag(locale), { style: "currency", currency }).format(value);
  }
  const text = new Intl.NumberFormat(tag(locale), { minimumFractionDigits: 2 }).format(value);
  return currency ? `${text} ${currency}` : text;
}
