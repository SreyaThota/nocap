// Every screen in every state, fed with the contract's recorded answers instead of a server: this
// covers the states a test cannot easily produce for real (a failed check, a PDF without XML, hints).
import { expect, test, type Page } from "@playwright/test";

import { example, expectAccessible, messages } from "./helpers";

const ID = "7b2e9d4c-1a3f-4e8b-9c5d-6f0a2b1c3d50";
const de = messages("de");
const en = messages("en");

const RESULTS = [
  "result-valid",
  "result-valid-with-notes",
  "result-valid-with-hints",
  "result-invalid",
  "result-invalid-vat-relevant",
  "result-invalid-format",
  "result-no-embedded-xml",
  "result-profile-not-allowed",
  "result-profile-not-covered-basic",
  "result-profile-not-covered-extended",
  "result-unsafe-xml",
  "result-unreadable-pdf",
  "result-unknown-document-type",
];

/** Answers the API's calls: the status answers in turn (the last one stays), then the result. */
async function serve(page: Page, statuses: string[], result?: unknown) {
  let asked = 0;
  await page.route("**/v1/checks/**", async (route) => {
    const request = route.request();
    if (request.method() === "DELETE") return route.fulfill({ status: 204 });
    if (new URL(request.url()).pathname.endsWith("/correction-request")) {
      return route.fulfill({ json: example("correction-draft") });
    }
    if (new URL(request.url()).pathname.endsWith("/result")) return route.fulfill({ json: result });
    const name = statuses[Math.min(asked++, statuses.length - 1)];
    if (name === "error-not-found") return route.fulfill({ status: 404, json: example(name) });
    return route.fulfill({ json: example(name) });
  });
}

async function open(page: Page, result: unknown) {
  await serve(page, ["check-status-done"], result);
  await page.goto(`/check/${ID}`);
  await expect(page.getByTestId("verdict")).toBeVisible();
}

for (const name of RESULTS) {
  test(`${name}: KoSIT's verdict and the headline as sent`, async ({ page }) => {
    const result = example(name);
    await open(page, result);
    const verdict = page.getByTestId("verdict");
    await expect(verdict).toHaveAttribute("data-outcome", result.validation.outcome);
    await expect(page.getByRole("heading", { level: 1 })).toHaveText(result.summary.de.headline);
    await expect(verdict).toContainText(de.result.verdict[result.validation.assessment ?? "notAsked"]);
    await expect(page.getByRole("heading", { level: 1 })).toBeFocused();
    await expect(page.getByRole("link", { name: de.evidence.reportXml })).toHaveCount(result.links.report_xml ? 1 : 0);
    await expect(page.getByText(de.delete.keep)).toBeVisible();
    await expect(page.getByText(de.footer.disclaimer)).toBeVisible();
    await expect(page.getByTestId("hints")).toHaveCount(result.hints.length ? 1 : 0);
    await expectAccessible(page);
  });
}

test("errors are grouped by who has to fix them, notes and hints are kept apart", async ({ page }) => {
  const result = example("result-invalid");
  const unexplained = { status: "unavailable", source: null, who_should_fix_it: null, de: null, en: null };
  result.findings.push({ ...result.findings[0], id: "f9", rule_id: "BR-XX-99", explanation: unexplained });
  result.hints = example("result-valid-with-hints").hints;
  await open(page, result);

  const sender = page.locator('[data-group="sender"]');
  await expect(sender.getByRole("heading")).toHaveText(de.findings.groups.sender);
  await expect(sender).toContainText(result.findings[0].explanation.de.what_to_do);
  await expect(sender).toContainText(de.findings.sourceModel);

  const unassigned = page.locator('[data-group="unassigned"]');
  await expect(unassigned.getByRole("heading")).toHaveText(de.findings.groups.unassigned);
  await expect(unassigned.getByText(result.findings[0].kosit_message).first()).toBeVisible(); // unfolded
  await expect(unassigned).toContainText(de.findings.unavailable);

  await expect(page.getByTestId("notes")).toContainText(result.findings[1].kosit_message);
  await expect(page.getByTestId("hints")).toContainText(de.hints.intro);
  await expect(page.getByTestId("hints")).not.toContainText("BR-");
  await expectAccessible(page);
});

test("markup in a model's text or in the invoice is shown as text, never run", async ({ page }) => {
  const markup = '<img src=x onerror="window.ran = true">';
  const result = example("result-invalid");
  result.findings[0].explanation.de.what_is_wrong = markup;
  result.invoice.seller_name = markup;
  await open(page, result);
  await expect(page.getByText(markup)).toHaveCount(2);
  await expect(page.locator("main img")).toHaveCount(0);
  expect(await page.evaluate(() => "ran" in window)).toBe(false);
});

test("a written explanation says it is not AI", async ({ page }) => {
  await open(page, example("result-invalid-vat-relevant"));
  await expect(page.getByText(de.findings.sourceReference).first()).toBeVisible();
  await expect(page.getByText(de.findings.sourceModel)).toHaveCount(0);
});

test("English: the same verdict, the API's English sentences, and the choice is kept", async ({ page }) => {
  const result = example("result-invalid");
  await open(page, result);
  await page.getByRole("button", { name: de.header.switchLabel }).click();
  await expect(page.locator("html")).toHaveAttribute("lang", "en");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(result.summary.en.headline);
  await expect(page.getByText(result.findings[0].explanation.en.what_to_do)).toBeVisible();
  await expect(page.getByText(en.footer.disclaimer)).toBeVisible();
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("lang", "en");
});

test("progress shows the three steps, then the result", async ({ page }) => {
  await serve(page, ["check-status-validating", "check-status-validating", "check-status-done"], example("result-valid"));
  await page.goto(`/check/${ID}`);
  const steps = page.locator("ol li");
  await expect(steps).toHaveCount(3);
  await expect(steps.nth(1)).toHaveAttribute("aria-current", "step");
  await expect(steps.nth(1)).toContainText(de.progress.steps.validate);
  await expectAccessible(page);
  await expect(page.getByTestId("verdict")).toBeVisible();
});

test("a failed check says the file was not judged", async ({ page }) => {
  await serve(page, ["check-status-failed"]);
  await page.goto(`/check/${ID}`);
  await expect(page.getByRole("alert").first()).toHaveText(de.errors.validator_unavailable);
  await expect(page.getByTestId("verdict")).toHaveCount(0);
  await expectAccessible(page);
});

test("a deleted or foreign check is said to be gone", async ({ page }) => {
  await serve(page, ["error-not-found"]);
  await page.goto(`/check/${ID}`);
  await expect(page.getByText(de.errors.not_found)).toBeVisible();
});

test("delete asks first, then deletes", async ({ page }) => {
  await open(page, example("result-valid"));
  await page.getByRole("button", { name: de.delete.button }).click();
  await expect(page.getByRole("button", { name: de.delete.yes })).toBeFocused();
  await expectAccessible(page);
  await page.getByRole("button", { name: de.delete.no }).press("Enter");
  await expect(page.getByRole("button", { name: de.delete.button })).toBeFocused(); // not lost
  await page.getByRole("button", { name: de.delete.button }).press("Enter");
  const deleted = page.waitForRequest((request) => request.method() === "DELETE");
  await page.getByRole("button", { name: de.delete.yes }).click();
  await deleted;
  await expect(page).toHaveURL(/\/\?deleted/);
  await expect(page.getByText(de.upload.deleted)).toBeVisible();
});

test("ask the sender: an editable draft to copy or open, and nothing is sent", async ({ page }) => {
  await open(page, example("result-invalid"));
  const asked = page.waitForRequest((r) => r.url().endsWith("/correction-request") && r.method() === "POST");
  await page.getByRole("button", { name: de.askSender.button }).click();
  expect((await asked).postDataJSON()).toEqual({ language: "de" });
  const draft = example("correction-draft");
  await expect(page.getByLabel(de.askSender.subject)).toBeFocused();
  await expect(page.getByLabel(de.askSender.subject)).toHaveValue(draft.subject);
  await expect(page.getByLabel(de.askSender.body)).toHaveValue(draft.body);
  await expect(page.getByTestId("draft-source")).toHaveText(de.askSender.source.template);
  await page.getByLabel(de.askSender.subject).fill("Neu");
  const link = page.getByRole("link", { name: de.askSender.open });
  await expect(link).toHaveAttribute("href", `mailto:?subject=Neu&body=${encodeURIComponent(draft.body)}`);
  await expect(page.getByText(de.askSender.nothingSent)).toBeVisible();
  await expectAccessible(page);
});

test("no draft button when KoSIT reported no error", async ({ page }) => {
  await open(page, example("result-valid"));
  await expect(page.getByRole("button", { name: de.askSender.button })).toHaveCount(0);
});

test("the link to an earlier check shows that check, not this one", async ({ page }) => {
  const earlier = example("result-valid");
  const current = example("result-valid-with-notes");
  const duplicate = { number: "123456XX", previous_check_id: earlier.id };
  current.hints = [{ code: "possible_duplicate", values: duplicate }];
  await page.route("**/v1/checks/**", (route) => {
    const path = new URL(route.request().url()).pathname;
    if (!path.endsWith("/result")) return route.fulfill({ json: example("check-status-done") });
    return route.fulfill({ json: path.includes(earlier.id) ? earlier : current });
  });
  await page.goto(`/check/${ID}`);
  await expect(page.getByTestId("verdict")).toHaveAttribute("data-outcome", "valid_with_notes");
  await page.getByRole("button", { name: de.delete.button }).click(); // an open question must not travel along
  await page.getByRole("link", { name: de.hints.previous }).click();
  await expect(page).toHaveURL(new RegExp(`/check/${earlier.id}$`));
  await expect(page.getByTestId("verdict")).toHaveAttribute("data-outcome", "valid");
  await expect(page.getByRole("button", { name: de.delete.yes })).toHaveCount(0);
  await expect(page.getByRole("heading", { level: 1 })).toBeFocused();
});

test.describe("upload", () => {
  const xml = { name: "a.xml", mimeType: "text/xml", buffer: Buffer.from("<x/>") };

  async function answer(page: Page, status: number, name: string) {
    await page.route("**/v1/checks", (route) => route.fulfill({ status, json: example(name) }));
    await serve(page, ["check-status-validating"]);
  }

  test("a file chosen with the keyboard alone is uploaded", async ({ page }) => {
    await answer(page, 202, "check-created");
    await page.goto("/");
    await expectAccessible(page);
    const input = page.locator("#file");
    for (let tabs = 0; tabs < 10; tabs++) {
      await page.keyboard.press("Tab");
      if (await input.evaluate((element) => element === document.activeElement)) break;
    }
    await expect(input).toBeFocused();
    const chooser = page.waitForEvent("filechooser");
    await page.keyboard.press("Enter");
    await (await chooser).setFiles(xml);
    await expect(page).toHaveURL(new RegExp(`/check/${example("check-created").id}$`));
  });

  test("after going back from a check, the next file can be uploaded", async ({ page }) => {
    await answer(page, 202, "check-created");
    await page.goto("/");
    await page.waitForLoadState("networkidle");
    await page.locator("#file").setInputFiles(xml);
    await expect(page).toHaveURL(/\/check\//);
    await page.goBack();
    await expect(page.locator("#file")).toBeEnabled();
    await expect(page.getByText(de.upload.uploading)).toHaveCount(0);
    await page.locator("#file").setInputFiles(xml);
    await expect(page).toHaveURL(/\/check\//);
  });

  test("a dropped file is uploaded", async ({ page }) => {
    await answer(page, 202, "check-created");
    await page.goto("/");
    await page.waitForLoadState("networkidle");
    const dataTransfer = await page.evaluateHandle(() => {
      const data = new DataTransfer();
      data.items.add(new File(["<x/>"], "a.xml", { type: "text/xml" }));
      return data;
    });
    await page.getByTestId("drop-zone").dispatchEvent("drop", { dataTransfer });
    await expect(page).toHaveURL(/\/check\//);
  });

  for (const [status, name, key] of [
    [415, "error-unsupported-type", "unsupported_type"],
    [413, "error-file-too-large", "file_too_large"],
  ] as const) {
    test(`a ${status} from the API is explained`, async ({ page }) => {
      await answer(page, status, name);
      await page.goto("/");
      await page.waitForLoadState("networkidle");
      await page.locator("#file").focus();
      await page.locator("#file").setInputFiles(xml);
      await expect(page.getByText(de.errors[key])).toBeVisible();
      await expect(page.locator("#file")).toBeFocused(); // the keyboard stays where it was
      await expect(page.locator("#file")).toHaveAccessibleDescription(new RegExp(de.errors[key].slice(0, 20)));
      await expectAccessible(page);
    });
  }

  test("too many uploads: says how long to wait", async ({ page }) => {
    await answer(page, 429, "error-rate-limited");
    await page.goto("/");
    await page.waitForLoadState("networkidle");
    await page.locator("#file").setInputFiles(xml);
    await expect(page.getByText(`${example("error-rate-limited").retry_after_seconds} Sekunden`)).toBeVisible();
  });

  test("a file over 10 MB is not even sent", async ({ page }) => {
    let sent = 0;
    await page.route("**/v1/checks", (route) => {
      sent++;
      return route.abort();
    });
    await page.goto("/");
    await page.waitForLoadState("networkidle");
    await page.locator("#file").setInputFiles({ ...xml, buffer: Buffer.alloc(10 * 1024 * 1024 + 1) });
    await expect(page.getByText(de.errors.file_too_large)).toBeVisible();
    expect(sent).toBe(0);
  });
});

for (const [path, title] of [
  ["/privacy", de.privacy.title],
  ["/imprint", de.imprint.title],
] as const) {
  test(`${path}: gaps are marked TODO and the disclaimer is there`, async ({ page }) => {
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1 })).toHaveText(title);
    expect(await page.locator("[data-todo]").count()).toBeGreaterThan(0);
    await expect(page.getByRole("alert").filter({ hasText: "Startblocker" })).toContainText("Startblocker");
    await expect(page.getByText(de.footer.disclaimer)).toBeVisible();
    await expectAccessible(page);
  });
}

test("an unknown page says so", async ({ page }) => {
  const response = await page.goto("/nothing-here");
  expect(response?.status()).toBe(404);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(de.notFound.title);
  await expectAccessible(page);
});
