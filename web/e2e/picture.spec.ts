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
  // A search that hides parts does not hide them in the picture, and it is kept.
  await page
    .getByRole("navigation", { name: "System tools" })
    .getByRole("button", { name: "Search" })
    .click();
  await page.getByLabel("Search by name or kind").fill("Part 1");
  await expect(page.locator(".react-flow__node").filter({ hasText: "Part 40" })).toHaveCount(0);
  await page.getByRole("button", { name: "Export", exact: true }).click();
  await expect(page.locator(".react-flow__node")).toHaveCount(40);
  await expect(page.getByText("Loading service categories…")).toHaveCount(0);
  // As close as it goes, so that many cards are outside the window.
  const zoomIn = page.getByRole("button", { name: "Zoom in" });
  while (await zoomIn.isEnabled()) await zoomIn.click();

  // Without a name, the file is named after the title of the design.
  let downloading = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download the picture" }).click();
  let download = await downloading;
  expect(download.suggestedFilename()).toBe("Large system.png");
  await expect(page.getByRole("status").filter({ hasText: "was downloaded" })).toBeVisible();

  const file = await readFile(await download.path());
  expect(file.subarray(1, 4).toString()).toBe("PNG");
  const width = file.readUInt32BE(16);
  const height = file.readUInt32BE(20);
  expect(width).toBeGreaterThanOrEqual(2400);
  expect(Math.max(width, height)).toBeLessThanOrEqual(8000);

  // Each card outside the window is drawn where it is in the system, not left blank. The place
  // of a card in the picture is measured as the picture measures it: every part, area, line and
  // label, with a margin.
  const outside = await page.locator(".react-flow__viewport").evaluate((viewport) => {
    const zoom = new DOMMatrixReadOnly(getComputedStyle(viewport).transform).a || 1;
    const origin = viewport.getBoundingClientRect();
    const box = (element: Element) => {
      const rect = element.getBoundingClientRect();
      return {
        left: (rect.left - origin.left) / zoom,
        top: (rect.top - origin.top) / zoom,
        right: (rect.right - origin.left) / zoom,
        bottom: (rect.bottom - origin.top) / zoom,
        width: rect.width,
        height: rect.height,
        inView:
          rect.right > 0 && rect.left < innerWidth && rect.bottom > 0 && rect.top < innerHeight,
      };
    };
    const all = Array.from(
      viewport.querySelectorAll(
        ".react-flow__node, .graph-area, .react-flow__edge path, .react-flow__edgelabel-renderer > *",
      ),
      box,
    ).filter((part) => part.width || part.height);
    const left = Math.floor(Math.min(...all.map((part) => part.left)) - 32);
    const top = Math.floor(Math.min(...all.map((part) => part.top)) - 32);
    const right = Math.ceil(Math.max(...all.map((part) => part.right)) + 32);
    const bottom = Math.ceil(Math.max(...all.map((part) => part.bottom)) + 32);
    return Array.from(viewport.querySelectorAll(".react-flow__node"), box)
      .filter((card) => !card.inView)
      .map((card) => ({
        left: (card.left - left) / (right - left),
        top: (card.top - top) / (bottom - top),
        right: (card.right - left) / (right - left),
        bottom: (card.bottom - top) / (bottom - top),
      }));
  });
  expect(outside.length).toBeGreaterThan(0);

  const drawn = await page.evaluate(
    async ({ data, cards }) => {
      const image = new Image();
      image.src = `data:image/png;base64,${data}`;
      await image.decode();
      const canvas = document.createElement("canvas");
      canvas.width = image.width;
      canvas.height = image.height;
      const context = canvas.getContext("2d");
      context?.drawImage(image, 0, 0);
      const marked = (left: number, top: number, right: number, bottom: number) => {
        const x = Math.floor(left * image.width);
        const y = Math.floor(top * image.height);
        const w = Math.max(1, Math.floor((right - left) * image.width));
        const h = Math.max(1, Math.floor((bottom - top) * image.height));
        const pixels = context?.getImageData(x, y, w, h).data ?? [];
        let count = 0;
        for (let index = 0; index < pixels.length; index += 4) {
          if ((pixels[index] ?? 255) < 100) count += 1;
        }
        return count / (w * h);
      };
      return {
        whole: marked(0, 0, 1, 1),
        cards: cards.map((card) => marked(card.left, card.top, card.right, card.bottom)),
      };
    },
    { data: file.toString("base64"), cards: outside },
  );
  expect(drawn.whole).toBeGreaterThan(0.002);
  for (const card of drawn.cards) expect(card).toBeGreaterThan(0.01);

  await page.getByLabel("Name of the system").fill("מערכת הזמנות");
  downloading = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download the picture" }).click();
  download = await downloading;
  expect(download.suggestedFilename()).toBe("מערכת הזמנות.png");

  await page
    .getByRole("navigation", { name: "System tools" })
    .getByRole("button", { name: "Search" })
    .click();
  await expect(page.getByLabel("Search by name or kind")).toHaveValue("Part 1");
  await expect(page.locator(".react-flow__node").filter({ hasText: "Part 40" })).toHaveCount(0);
});
