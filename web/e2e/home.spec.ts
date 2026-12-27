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

test("canvas nodes support keyboard selection and deselection", async ({ page }) => {
  await page.goto("/");

  const application = page.locator(".react-flow__node").filter({ hasText: "Application service" });
  const database = page.locator(".react-flow__node").filter({ hasText: "Relational database" });
  await application.focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { level: 3, name: "Application service" })).toBeVisible();
  await database.focus();
  await page.keyboard.press("Space");
  await expect(page.getByRole("heading", { level: 3, name: "Relational database" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(
    page.getByText("Select a component to see its evidence and dependencies."),
  ).toBeVisible();
});

test("the graph fits a narrow canvas initially and with both fit controls", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 800 });
  await page.goto("/");

  const canvas = page.locator(".graph-canvas");
  const nodes = page.locator(".react-flow__node");
  const expectNodesInside = async () => {
    await expect(async () => {
      const bounds = await canvas.boundingBox();
      expect(bounds).not.toBeNull();
      if (!bounds) throw new Error("Graph canvas has no bounds");
      for (const node of await nodes.all()) {
        const box = await node.boundingBox();
        expect(box).not.toBeNull();
        if (!box) throw new Error("Graph node has no bounds");
        expect(box.x).toBeGreaterThanOrEqual(bounds.x);
        expect(box.x + box.width).toBeLessThanOrEqual(bounds.x + bounds.width);
      }
    }).toPass();
  };
  await expect(nodes).toHaveCount(3);
  await expectNodesInside();
  await page.getByRole("button", { name: "zoom in" }).click();
  await page.getByRole("button", { name: "Zoom to fit" }).click();
  await expectNodesInside();
  await page.getByRole("button", { name: "zoom in" }).click();
  await page.getByRole("button", { name: "fit view" }).click();
  await expectNodesInside();
});

for (const colorScheme of ["light", "dark"] as const) {
  test(`graph connections use the accent color in ${colorScheme} mode`, async ({ page }) => {
    await page.emulateMedia({ colorScheme });
    await page.goto("/");
    const edge = page.locator(".react-flow__edge-path").first();
    await expect(edge).toBeAttached();
    const colors = await edge.evaluate((element) => ({
      stroke: getComputedStyle(element).stroke,
      accent: getComputedStyle(document.documentElement).getPropertyValue("--color-accent").trim(),
    }));
    expect(colors.stroke).toBe(colorScheme === "light" ? "rgb(23, 99, 77)" : "rgb(164, 232, 193)");
    expect(colors.accent).toBe(colorScheme === "light" ? "#17634d" : "#a4e8c1");
  });
}
