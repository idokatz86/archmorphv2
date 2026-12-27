import { expect, test } from "@playwright/test";

test("the server delivers the web app", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));

  await page.goto("/");

  await expect(page.getByRole("heading", { name: "Archmorph" })).toBeVisible();
  expect(errors).toEqual([]);
});
