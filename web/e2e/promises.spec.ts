import { readFile } from "node:fs/promises";
import { expect, type Page, test } from "@playwright/test";

const part = (id: string, name: string, kind: string, provider: string, more = {}) => ({
  id,
  name,
  kind,
  provider,
  region: null,
  evidence: { source: "text", status: "stated" },
  ...more,
});
const link = (source: string, target: string, kind: string) => ({
  id: `${source} to ${target}`,
  source,
  target,
  kind,
  kind_status: "stated",
  evidence: { source: "text", status: "stated" },
});
const design = {
  formatVersion: 1,
  terraform: "",
  captureKind: "description",
  description: "A support agent",
  original: {
    nodes: [
      part("agent", "Support agent", "aws_bedrockagentcore_agent_runtime", "aws"),
      part("orders", "Order service", "aws_lambda_function", "aws"),
      part("data", "נתוני לקוחות", "aws_db_instance", "aws", {
        region: "us-east-1",
        zones: ["us-east-1a"],
      }),
      part("email", "Email", "archmorph_external", "other"),
    ],
    connections: [
      link("agent", "orders", "sends_to"),
      link("orders", "data", "needs"),
      link("agent", "email", "sends_to"),
    ],
  },
  warnings: [],
  variant: null,
  variantDescription: "",
  version: "original",
  cloud: "aws",
  morphType: "cloud",
  failureType: "node",
  failureValue: "",
};

const open = (page: Page, saved: unknown) =>
  page.getByLabel("Open design").setInputFiles({
    name: "design.json",
    mimeType: "application/json",
    buffer: Buffer.from(JSON.stringify(saved)),
  });
const showPromises = async (page: Page) => {
  await page.getByRole("button", { name: /^Test/ }).click();
  await page.getByRole("button", { name: /^Promises/ }).click();
};
const noSideways = (page: Page) =>
  page.evaluate(() => {
    const panel = document.querySelector(".panel-body") as HTMLElement;
    const shell = panel.parentElement as HTMLElement;
    return (
      document.documentElement.scrollWidth <= window.innerWidth &&
      shell.scrollWidth <= shell.clientWidth + 1
    );
  });

for (const width of [320, 1440]) {
  test(`a promise breaks, is repaired, saved and opened at ${width} pixels`, async ({
    page,
  }, testInfo) => {
    await page.setViewportSize({ width, height: 900 });
    page.on("dialog", (dialog) => dialog.accept());
    await page.goto("/");
    await open(page, design);
    await showPromises(page);
    const list = page.getByRole("list", { name: "Your promises" });

    await page.getByRole("button", { name: "… can never reach …" }).click();
    const parts = page.getByRole("list", { name: "Parts" });
    await parts.getByRole("button", { name: "Support agent" }).click();
    await page.getByRole("button", { name: /^Next/ }).click();
    await expect(parts.getByRole("button", { name: "Support agent" })).toBeDisabled();
    await parts.getByRole("button", { name: "נתוני לקוחות" }).click();
    expect(await noSideways(page)).toBe(true);
    await page.screenshot({ path: testInfo.outputPath("writing.png") });
    await page.getByRole("button", { name: "Check this promise" }).click();

    await expect(list.getByRole("button", { name: /^Broken/ })).toBeVisible();
    await expect(page.getByText("Order service uses נתוני לקוחות.")).toBeVisible();
    await expect(page.locator(".react-flow__node", { hasText: "Reached" })).toHaveCount(1);
    expect(await noSideways(page)).toBe(true);
    await page.screenshot({ path: testInfo.outputPath("broken.png") });

    // The link that breaks it is removed in the panel of the part.
    await page.getByRole("button", { name: "Close panel" }).click();
    await page
      .locator('.react-flow__node[data-id="orders"]')
      .evaluate((node: HTMLElement) => node.focus());
    await page.keyboard.press("Enter");
    await page
      .getByRole("list", { name: "Links" })
      .getByRole("listitem")
      .filter({ hasText: "Order service needs" })
      .getByRole("button", { name: "Remove" })
      .click();
    await expect(page.getByText("1 promise now holds with this change.")).toBeVisible();
    await page.screenshot({ path: testInfo.outputPath("changed.png") });
    await page.getByRole("button", { name: "Show promises" }).click();
    await expect(list.getByRole("button", { name: /^Holds/ })).toBeVisible();
    await expect(page.getByText(/facts in the design were guessed/)).toBeVisible();
    await page.screenshot({ path: testInfo.outputPath("holds.png") });

    const download = page.waitForEvent("download");
    await page.keyboard.press("Escape");
    if (width === 320) await page.getByRole("button", { name: "Archmorph menu" }).click();
    await page.getByRole("button", { name: "Save", exact: true }).click();
    const saved = JSON.parse(
      (await readFile((await (await download).path()) as string)).toString(),
    );
    expect(saved.promises).toEqual([
      { id: "promise-1", kind: "never_reaches", sources: ["agent"], targets: ["data"] },
    ]);
    await open(page, saved);
    await showPromises(page);
    await expect(list.getByRole("button", { name: /^Holds/ })).toBeVisible();

    await open(page, { ...saved, promises: [{ id: "x", kind: "always_fast", parts: ["a"] }] });
    await expect(page.getByRole("alert")).toContainText("invalid data");
  });
}

for (const width of [390, 1440]) {
  test(`a part marked sensitive stands in a promise at ${width} pixels`, async ({
    page,
  }, testInfo) => {
    await page.setViewportSize({ width, height: 900 });
    page.on("dialog", (dialog) => dialog.accept());
    await page.goto("/");
    await open(page, design);
    const card = page.locator('.react-flow__node[data-id="data"]');
    await card.evaluate((node: HTMLElement) => node.focus());
    await page.keyboard.press("Enter");
    await page.getByRole("button", { name: "Correct this" }).click();
    await page.getByRole("checkbox", { name: "Sensitive" }).check();
    await page.getByRole("button", { name: "Save correction" }).click();
    await expect(card.locator(".part-marks")).toHaveText("Sensitive");
    await page.screenshot({ path: testInfo.outputPath("marked.png") });

    // A mark is undone and redone like any other correction.
    await page.keyboard.press("Control+z");
    await expect(card.locator(".part-marks")).toHaveCount(0);
    await page.keyboard.press("Control+Shift+z");
    await expect(card.locator(".part-marks")).toHaveText("Sensitive");

    await page.keyboard.press("Escape");
    await showPromises(page);
    await page.getByRole("button", { name: "… can never reach …" }).click();
    await page
      .getByRole("list", { name: "Parts" })
      .getByRole("button", { name: "Support agent" })
      .click();
    await page.getByRole("button", { name: /^Next/ }).click();
    await page.getByRole("button", { name: /^Something sensitive/ }).click();
    await page.getByRole("button", { name: "Check this promise" }).click();
    const list = page.getByRole("list", { name: "Your promises" });
    await expect(list.getByRole("button", { name: /^Broken/ })).toBeVisible();
    await expect(list).toContainText("Support agent can never reach something sensitive");
    await page.screenshot({ path: testInfo.outputPath("promise.png") });

    const download = page.waitForEvent("download");
    await page.keyboard.press("Escape");
    if (width < 700) await page.getByRole("button", { name: "Archmorph menu" }).click();
    await page.getByRole("button", { name: "Save", exact: true }).click();
    const saved = JSON.parse(
      (await readFile((await (await download).path()) as string)).toString(),
    );
    expect(saved.corrections.data.marks).toEqual(["sensitive"]);
    expect(saved.promises[0].targets).toEqual({ mark: "sensitive" });
  });
}
