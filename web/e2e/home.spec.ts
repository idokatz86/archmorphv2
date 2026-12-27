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
