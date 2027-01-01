import { readFile } from "node:fs/promises";
import { expect, test } from "@playwright/test";

const part = (id: string, kind: string, area: string) => ({
  id,
  name: id,
  kind,
  provider: "azure",
  region: null,
  zones: [],
  area,
  evidence: { source: `Why ${id} is here`, status: "proposed" },
});
const link = (source: string, target: string) => ({
  id: `${source}-${target}`,
  source,
  target,
  kind: "sends_to",
  kind_status: "proposed",
  evidence: { source: "Calls", status: "proposed" },
});
const kinds = [
  "azurerm_api_management",
  "azurerm_linux_function_app",
  "azurerm_storage_account",
  "azurerm_key_vault",
  "azurerm_servicebus_queue",
];
const nodes = Array.from({ length: 40 }, (_, index) =>
  part(`Part ${index + 1}`, kinds[index % kinds.length] ?? "", `Area ${(index % 4) + 1}`),
);
const design = {
  nodes,
  connections: nodes.slice(1).map((node, index) => link(nodes[index]?.id ?? "", node.id)),
  warnings: [],
  design: {
    title: "Large system",
    summary: "Forty parts in four areas.",
    assumptions: [],
    questions: [],
  },
};

test("downloads the picture of a system that is larger than the window", async ({ page }) => {
  await page.route("**/api/design", (route) => route.fulfill({ json: design }));
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/");
  await page.getByRole("textbox", { name: "Terraform" }).fill("Create a large system on Azure");
  await page.getByRole("button", { name: "Design it", exact: true }).click();
  await expect(page.locator(".react-flow__node").filter({ hasText: "Part 40" })).toHaveCount(1);
  await page.getByRole("button", { name: "Export", exact: true }).click();
  await page.getByLabel("Name of the system").fill("מערכת הזמנות");

  const downloading = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download the picture" }).click();
  const download = await downloading;
  expect(download.suggestedFilename()).toBe("מערכת הזמנות.png");
  await expect(page.getByRole("status").filter({ hasText: "was downloaded" })).toBeVisible();

  const file = await readFile(await download.path());
  expect(file.subarray(1, 4).toString()).toBe("PNG");
  const width = file.readUInt32BE(16);
  const height = file.readUInt32BE(20);
  expect(width).toBeGreaterThanOrEqual(2400);
  expect(Math.max(width, height)).toBeLessThanOrEqual(8000);

  // The picture holds more than the window, and much of it is drawn, not blank.
  const drawn = await page.evaluate(async (data) => {
    const image = new Image();
    image.src = `data:image/png;base64,${data}`;
    await image.decode();
    const canvas = document.createElement("canvas");
    canvas.width = image.width;
    canvas.height = image.height;
    const context = canvas.getContext("2d");
    context?.drawImage(image, 0, 0);
    const pixels = context?.getImageData(0, 0, image.width, image.height).data ?? [];
    let marked = 0;
    for (let index = 0; index < pixels.length; index += 4) {
      if ((pixels[index] ?? 255) < 100) marked += 1;
    }
    return marked / (image.width * image.height);
  }, file.toString("base64"));
  expect(drawn).toBeGreaterThan(0.002);
  const nodes = await page.locator(".react-flow__node").count();
  const inView = await page.locator(".react-flow__node").evaluateAll(
    (cards) =>
      cards.filter((card) => {
        const box = card.getBoundingClientRect();
        return box.right > 0 && box.left < innerWidth && box.bottom > 0 && box.top < innerHeight;
      }).length,
  );
  expect(inView).toBeLessThan(nodes);
});
