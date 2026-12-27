import { expect, test } from "@playwright/test";

test("the homepage delivers all four planned actions", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));

  await page.goto("/");

  await expect(
    page.getByRole("heading", { level: 1, name: "Reshape any system. Test before you build." }),
  ).toBeVisible();
  await expect(page.getByRole("listitem")).toHaveCount(4);
  await expect(page.getByText("These capabilities are planned.")).toBeVisible();
  await expect(page.locator("main")).toHaveCount(1);
  expect(errors).toEqual([]);
});

test("the homepage fits a 320px viewport", async ({ page }, testInfo) => {
  await page.setViewportSize({ width: 320, height: 800 });
  await page.goto("/");

  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(
    true,
  );
  await page.screenshot({ path: testInfo.outputPath("home-320.png"), fullPage: true });
});

test("the homepage follows the system dark color scheme", async ({ page }, testInfo) => {
  await page.emulateMedia({ colorScheme: "dark" });
  await page.goto("/");

  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  expect(
    await page.locator("body").evaluate((body) => getComputedStyle(body).backgroundColor),
  ).toBe("rgb(16, 24, 20)");
  await page.screenshot({ path: testInfo.outputPath("home-dark.png"), fullPage: true });
});

test("the example graph supports mouse selection, search, and its table", async ({ page }) => {
  await page.goto("/");

  await expect(page.getByRole("heading", { level: 2, name: "Explore an example" })).toBeVisible();
  await page.getByRole("button", { name: "Zoom to fit" }).click();
  await page.locator(".react-flow__node").filter({ hasText: "Application service" }).click();
  await expect(page.getByRole("heading", { level: 3, name: "Application service" })).toBeVisible();
  await expect(page.getByText(/Evidence: Stated — Synthetic three-tier example/)).toBeVisible();
  await expect(page.getByRole("heading", { level: 4, name: "Depends on" })).toBeVisible();

  await page.getByLabel("Search by name or kind").fill("database");
  await expect(page.getByText("1 of 3 components")).toBeVisible();
  await expect(page.locator(".react-flow__node")).toHaveCount(1);

  await page.getByLabel("Search by name or kind").fill("application_service");
  await expect(page.getByText("1 of 3 components")).toBeVisible();
  await expect(page.locator(".react-flow__node")).toContainText("Application service");

  await page.getByText("View the same graph as tables").click();
  await expect(page.getByRole("table", { name: "Components" })).toBeVisible();
  await expect(page.getByRole("table", { name: "Connections" })).toBeVisible();
});

test("the graph table can select a component using the keyboard", async ({ page }, testInfo) => {
  await page.goto("/");

  await page.getByText("View the same graph as tables").focus();
  await page.keyboard.press("Enter");
  const component = page.getByRole("button", { name: "Relational database" });
  await component.focus();
  await page.keyboard.press("Enter");

  await expect(page.getByRole("heading", { level: 3, name: "Relational database" })).toBeVisible();
  await expect(component).toHaveAttribute("aria-pressed", "true");
  await page.screenshot({ path: testInfo.outputPath("graph-selection.png"), fullPage: true });
});
