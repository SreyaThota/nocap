import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import AxeBuilder from "@axe-core/playwright";
import { expect, type Page } from "@playwright/test";

export const repoFile = (path: string) => fileURLToPath(new URL(`../../${path}`, import.meta.url));

/** A recorded answer from contracts/examples/, the same files the API's tests are held to. */
export const example = (name: string) =>
  JSON.parse(readFileSync(repoFile(`contracts/examples/${name}.json`), "utf-8"));

export const messages = (locale: "de" | "en") =>
  JSON.parse(readFileSync(repoFile(`frontend/messages/${locale}.json`), "utf-8"));

/** No WCAG 2.2 A or AA problem that axe can find, folded parts included, and nothing wider than the screen. */
export async function expectAccessible(page: Page) {
  await page.evaluate(() => document.querySelectorAll("details").forEach((details) => (details.open = true)));
  const tags = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"];
  const { violations } = await new AxeBuilder({ page }).withTags(tags).analyze();
  expect(violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`)).toEqual([]);
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow, "the page scrolls sideways").toBeLessThanOrEqual(0);
}
