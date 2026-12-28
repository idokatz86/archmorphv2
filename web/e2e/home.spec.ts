import { readFile } from "node:fs/promises";
import { expect, type Page, test } from "@playwright/test";

test("saves, validates and restores stress questions and inputs", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Web shop on AWS" }).click();
  await page.getByRole("button", { name: "Test", exact: true }).click();
  await page.getByLabel("Fail a").selectOption("region");
  await page.getByLabel("Region name").fill("us-east-1");

  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  const legacy = JSON.parse((await readFile((await (await download).path()) as string)).toString());
  delete legacy.question;
  delete legacy.multiplier;

  await page.getByLabel("Question").selectOption("traffic");
  await page.getByLabel("Component", { exact: true }).selectOption("aws_ecs_service.shop");
  await page.getByLabel("Traffic multiplier").fill("3.5");
  const trafficDownload = page.waitForEvent("download");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  const traffic = JSON.parse(
    (await readFile((await (await trafficDownload).path()) as string)).toString(),
  );
  expect(traffic).toMatchObject({
    question: "traffic",
    multiplier: "3.5",
    failureType: "node",
    failureValue: "aws_ecs_service.shop",
  });
  const open = async (design: unknown) =>
    page.getByLabel("Open design").setInputFiles({
      name: "design.json",
      mimeType: "application/json",
      buffer: Buffer.from(JSON.stringify(design)),
    });
  page.on("dialog", (dialog) => dialog.accept());
  await page.getByLabel("Question").selectOption("compromise");
  await open(traffic);
  await page.getByRole("button", { name: "Test", exact: true }).click();
  await expect(page.getByLabel("Question")).toHaveValue("traffic");
  await expect(page.getByLabel("Traffic multiplier")).toHaveValue("3.5");
  await expect(page.getByLabel("Component", { exact: true })).toHaveValue("aws_ecs_service.shop");
  await page.getByRole("button", { name: "Test traffic" }).click();
  await expect(page.getByText("Stress test complete.")).toBeVisible();

  await open({ ...traffic, question: "invalid" });
  await expect(page.getByRole("alert")).toContainText("invalid data");
  await open({ ...traffic, failureType: "region" });
  await expect(page.getByRole("alert")).toContainText("invalid data");
  await open({ ...traffic, multiplier: 3 });
  await expect(page.getByRole("alert")).toContainText("invalid data");
  await open(legacy);
  await page.getByRole("button", { name: "Test", exact: true }).click();
  await expect(page.getByLabel("Question")).toHaveValue("failure");
  await expect(page.getByLabel("Fail a")).toHaveValue("region");
  await expect(page.getByLabel("Region name")).toHaveValue("us-east-1");
  await page.getByLabel("Question").selectOption("compromise");
  await page.getByLabel("Question").selectOption("failure");
  await expect(page.getByLabel("Fail a")).toHaveValue("node");
  await page.getByRole("button", { name: "Test failure" }).click();
  await expect(page.getByText("Stress test complete.")).toBeVisible();
  await page.getByLabel("Component", { exact: true }).selectOption("aws_ecs_service.shop");
  await page.getByLabel("Question").selectOption("compromise");
  const compromiseDownload = page.waitForEvent("download");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  const compromise = JSON.parse(
    (await readFile((await (await compromiseDownload).path()) as string)).toString(),
  );
  expect(compromise).toMatchObject({
    question: "compromise",
    failureType: "node",
    failureValue: "",
  });
  await page.getByLabel("Question").selectOption("failure");
  await open(compromise);
  await page.getByRole("button", { name: "Test", exact: true }).click();
  await expect(page.getByLabel("Question")).toHaveValue("compromise");
  await page.getByRole("button", { name: "Test reach" }).click();
  await expect(page.getByText("Stress test complete.")).toBeVisible();
});

test("wraps long stress results and receiver buttons on narrow screens", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 800 });
  const id = "component".repeat(30);
  const receiver = "receiver".repeat(30);
  const node = (nodeId: string) => ({
    id: nodeId,
    name: nodeId,
    kind: "unknown",
    provider: "other",
    region: null,
    evidence: { source: "text", status: "stated" },
  });
  await page.route("**/api/capture/description", (route) =>
    route.fulfill({ json: { nodes: [node(id), node(receiver)], connections: [], warnings: [] } }),
  );
  await page.route("**/api/stress/traffic", (route) =>
    route.fulfill({
      json: {
        multiplier: 2,
        assumption: id,
        affected: [
          {
            node_id: id,
            path: [id],
            status: "likely_bottleneck",
            note: id,
            scaling_mode: "unknown",
            buffer_warning: null,
            possible_receivers: [{ node_id: receiver, depends_on: id }],
          },
        ],
      },
    }),
  );
  await page.goto("/");
  await page.getByRole("textbox", { name: "Terraform" }).fill("A system");
  await page.getByRole("button", { name: "Show my system" }).click();
  await page.getByRole("button", { name: "Test", exact: true }).click();
  await page.getByLabel("Question").selectOption("traffic");
  await page.getByRole("button", { name: "Test traffic" }).click();
  const stress = page.getByRole("complementary", { name: "test panel" });
  await expect(stress.getByRole("button", { name: /Test traffic from/ })).toBeVisible();
  expect(await stress.evaluate((element) => element.scrollWidth <= element.clientWidth)).toBe(true);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});

test("asks both new stress questions against the server", async ({ page }, testInfo) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Web shop on AWS" }).click();
  await page.getByRole("button", { name: "Test", exact: true }).click();
  await page.getByLabel("Question").selectOption("compromise");
  await page.getByLabel("Component", { exact: true }).selectOption("aws_ecs_service.shop");
  await page.getByRole("button", { name: "Test reach" }).click();
  await expect(page.getByRole("heading", { name: "Limits" })).toBeVisible();
  await expect(page.getByText("Reach is based on dependencies only.")).toBeVisible();
  await expect(page.locator('.react-flow__node[data-id="aws_ecs_service.shop"]')).toContainText(
    "Reachable",
  );
  await page.getByLabel("Question").selectOption("traffic");
  await page.getByLabel("Component", { exact: true }).selectOption("aws_ecs_service.shop");
  await page.getByLabel("Traffic multiplier").fill("3");
  await page.getByRole("button", { name: "Test traffic" }).click();
  await expect(page.getByRole("heading", { name: "Assumption" })).toBeVisible();
  await expect(page.getByText(/multiplier is passed on unchanged/)).toBeVisible();
  await expect(page.getByRole("heading", { name: "Results in server order" })).toBeVisible();
  await page
    .getByRole("button", { name: /Test traffic from/ })
    .first()
    .click();
  await expect(page.getByText(/Stress test complete/)).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath("stress.png") });
  await testInfo.attach("stress", {
    path: testInfo.outputPath("stress.png"),
    contentType: "image/png",
  });
});

const tools = (page: Page) => page.getByRole("navigation", { name: "System tools" });
const versions = (page: Page) => page.getByRole("group", { name: "System version" });
const node = (page: Page, id: string) => page.locator(`.react-flow__node[data-id="${id}"]`);

async function showWebShop(page: Page) {
  await page.goto("/");
  await page.getByRole("button", { name: "Web shop on AWS" }).click();
  await expect(tools(page)).toBeVisible();
}

async function openMenuItem(page: Page, name: string) {
  await page.getByRole("button", { name: "Archmorph menu" }).click();
  await page.getByRole("button", { name, exact: true }).click();
}

async function createNewVersion(page: Page) {
  await tools(page).getByRole("button", { name: "Change" }).click();
  await page.getByRole("button", { name: "Create new version" }).click();
  await expect(page.getByText("Morph complete.")).toBeVisible();
}

test("reads descriptions and diagrams, handles 503 and cancellation, and saves without images", async ({
  page,
}, testInfo) => {
  await page.setViewportSize({ width: 320, height: 800 });
  await page.emulateMedia({ colorScheme: "dark" });
  const image = await readFile("../evals/live/cases/azure-claims.png");
  const graph = {
    nodes: [
      {
        id: "n",
        name: "Mystery",
        kind: "unknown",
        provider: "other",
        region: null,
        evidence: { source: "diagram", status: "inferred" },
      },
    ],
    connections: [],
    warnings: ["Check the connection."],
  };
  let descriptionCalls = 0;
  await page.route("**/api/capture/description", async (route) => {
    descriptionCalls += 1;
    expect(route.request().postDataJSON()).toEqual({ text: "A small system" });
    await route.fulfill(
      descriptionCalls === 1
        ? { status: 503, json: { detail: "Model is not set up." } }
        : { json: graph },
    );
  });
  let release: (() => void) | undefined;
  let diagramCalls = 0;
  await page.route("**/api/capture/diagram", async (route) => {
    diagramCalls += 1;
    expect(route.request().postDataJSON()).toEqual({
      name: "system.png",
      data: image.toString("base64"),
    });
    if (diagramCalls === 1)
      await new Promise<void>((resolve) => {
        release = resolve;
      });
    await route.fulfill({ json: graph }).catch(() => {});
  });
  page.on("dialog", (dialog) => dialog.accept());
  await page.goto("/");
  await page.getByRole("textbox", { name: "Terraform" }).fill("A small system");
  await expect(page.getByText("Reading this as a description.")).toBeVisible();
  await page.getByRole("button", { name: "Show my system" }).click();
  await expect(page.getByRole("alert")).toContainText("Model is not set up.");
  await expect(page.getByLabel("Description")).toHaveValue("A small system");
  await page.getByRole("button", { name: "Show my system" }).click();
  await page.getByRole("button", { name: "2 things to check" }).click();
  await expect(page.getByText("Check the connection.")).toBeVisible();
  await expect(page.getByText("Mystery: inferred, unknown kind")).toBeVisible();

  await openMenuItem(page, "Start from other text");
  await expect(page.getByLabel("Description")).toHaveValue("A small system");
  await page.getByLabel("Add a picture").setInputFiles({
    name: "large.png",
    mimeType: "image/png",
    buffer: Buffer.alloc(5 * 1024 * 1024 + 1),
  });
  await expect(page.getByRole("alert")).toContainText("at most 5 MB");
  await page.getByLabel("Add a picture").setInputFiles({
    name: "system.png",
    mimeType: "image/png",
    buffer: image,
  });
  await expect(page.getByText("Reading this as a picture.")).toBeVisible();
  await expect(page.getByAltText("Selected architecture diagram")).toHaveJSProperty(
    "naturalWidth",
    1300,
  );
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(
    true,
  );
  await page.screenshot({ path: testInfo.outputPath("capture-dark-mobile.png") });
  await testInfo.attach("capture-dark-mobile", {
    path: testInfo.outputPath("capture-dark-mobile.png"),
    contentType: "image/png",
  });
  await page.getByRole("button", { name: "Show my system" }).click();
  await expect(page.getByRole("button", { name: "Cancel capture" })).toBeVisible();
  await expect.poll(() => diagramCalls).toBe(1);
  await page.getByRole("button", { name: "Cancel capture" }).click();
  release?.();
  await expect(page.getByText("Capture cancelled.")).toBeVisible();
  await expect(tools(page)).toHaveCount(0);
  await page.getByRole("button", { name: "Show my system" }).click();
  await expect(tools(page)).toBeVisible();
  await expect(node(page, "n")).toContainText("Mystery");
  const downloadPromise = page.waitForEvent("download");
  await openMenuItem(page, "Save");
  const saved = JSON.parse(
    (await readFile((await (await downloadPromise).path()) as string)).toString(),
  );
  expect(saved.captureKind).toBe("diagram");
  expect(saved.description).toBe("A small system");
  expect(JSON.stringify(saved)).not.toContain(image.toString("base64"));
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(
    true,
  );
});

test("the homepage starts with an architecture input", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));

  await page.goto("/");

  await expect(
    page.getByRole("heading", { level: 1, name: "What does your system look like?" }),
  ).toBeVisible();
  await expect(page.getByRole("textbox", { name: "Terraform" })).toBeVisible();
  await expect(page.getByText(/Reading this as/)).toHaveCount(0);
  await expect(page.getByRole("navigation", { name: "System tools" })).toHaveCount(0);
  await expect(page.locator("main")).toHaveCount(1);
  expect(errors).toEqual([]);
});

test("compares, saves and reopens a design without storing it", async ({ page }, testInfo) => {
  let comparisons = 0;
  page.on("request", (request) => {
    if (request.url().endsWith("/api/compare")) comparisons += 1;
  });
  await showWebShop(page);
  await createNewVersion(page);
  expect(comparisons).toBe(0);
  await tools(page).getByRole("button", { name: "Compare" }).click();
  await page.getByRole("button", { name: "What changed" }).click();
  await expect(page.getByRole("heading", { name: "Changed components" })).toBeVisible();
  await expect(
    page.getByRole("region", { name: "What changed" }).getByText(/aws_ecs_service.*azurerm/),
  ).toBeVisible();
  expect(comparisons).toBe(1);
  await versions(page).getByRole("button", { name: "Original" }).click();
  await expect(versions(page).getByRole("button", { name: "Original" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await page.getByRole("button", { name: /\(aws_ecs_service.shop\)/ }).click();
  await expect(versions(page).getByRole("button", { name: "New version" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await expect(page.locator("#selected-node-title")).toContainText("shop");
  await tools(page).getByRole("button", { name: "Test" }).click();
  await page.getByLabel("Component", { exact: true }).selectOption("aws_ecs_service.shop");
  await page.getByRole("button", { name: "Test failure" }).click();
  await expect(page.getByText("Stress test complete.")).toBeVisible();
  await page.getByRole("button", { name: "Export", exact: true }).click();
  await page.getByRole("button", { name: "Export shown graph" }).click();
  await expect(page.getByText("Export complete.")).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath("studio-compare.png") });
  await testInfo.attach("studio-compare", {
    path: testInfo.outputPath("studio-compare.png"),
    contentType: "image/png",
  });
  const downloadPromise = page.waitForEvent("download");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  const download = await downloadPromise;
  expect(download.suggestedFilename()).toBe("archmorph-design.json");
  const data = await readFile((await download.path()) as string);
  const saved = JSON.parse(data.toString());
  expect(saved.terraform).toContain('resource "aws_ecs_service" "shop"');
  expect(saved.formatVersion).toBe(1);
  expect(saved.version).toBe("variant");
  expect(saved.stress).toBeUndefined();
  expect(saved.ship).toBeUndefined();
  expect(saved.failureType).toBe("node");
  expect(saved.failureValue).toBe("aws_ecs_service.shop");
  expect(await page.evaluate(() => [localStorage.length, sessionStorage.length])).toEqual([0, 0]);

  await page.reload();
  await page.getByRole("textbox", { name: "Terraform" }).fill("unsaved changes");
  const input = page.getByRole("textbox", { name: "Description" });
  const open = () =>
    page
      .getByLabel("Open design")
      .setInputFiles({ name: "design.json", mimeType: "application/json", buffer: data });
  page.once("dialog", (dialog) => dialog.dismiss());
  await open();
  await expect(input).toHaveValue("unsaved changes");
  await expect(tools(page)).toHaveCount(0);
  page.once("dialog", (dialog) => dialog.accept());
  await open();
  await expect(page.getByText("Design opened.")).toBeVisible();
  await expect(versions(page).getByRole("button", { name: "New version" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await tools(page).getByRole("button", { name: "Test" }).click();
  await expect(page.getByLabel("Fail a")).toHaveValue("node");
  await expect(page.getByLabel("Component", { exact: true })).toHaveValue("aws_ecs_service.shop");
  await expect(page.getByText("Stress test complete.")).toHaveCount(0);
  await expect(page.getByText("Export complete.")).toHaveCount(0);
  await tools(page).getByRole("button", { name: "Change" }).click();
  await expect(page.getByText("New version: Cloud morph · AZURE")).toBeVisible();
  await tools(page).getByRole("button", { name: "Compare" }).click();
  await expect(page.getByRole("heading", { name: "Changed components" })).toHaveCount(0);
  await page.getByRole("button", { name: "What changed" }).click();
  await expect(page.getByRole("heading", { name: "Changed components" })).toBeVisible();
  await createNewVersion(page);
  await tools(page).getByRole("button", { name: "Compare" }).click();
  await expect(page.getByRole("heading", { name: "Changed components" })).toHaveCount(0);
  page.once("dialog", (dialog) => dialog.accept());
  await openMenuItem(page, "Start from other text");
  await expect(page.getByRole("textbox", { name: "Terraform" })).toHaveValue(saved.terraform);
});

test("refuses hostile files without losing work and asks before replacing it", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("textbox", { name: "Terraform" }).fill("unsaved work");
  const input = page.getByLabel("Open design");
  const upload = (buffer: Buffer) =>
    input.setInputFiles({ name: "design.json", mimeType: "application/json", buffer });
  const dialogs: string[] = [];
  page.on("dialog", (dialog) => {
    dialogs.push(dialog.message());
    void dialog.accept();
  });
  await upload(Buffer.from("{"));
  await expect(page.getByRole("alert")).toContainText("valid JSON");
  await upload(Buffer.from('{"formatVersion":2}'));
  await expect(page.getByRole("alert")).toContainText("format version");
  await upload(
    Buffer.from(
      JSON.stringify({
        formatVersion: 1,
        terraform: "bad",
        original: {
          nodes: [],
          connections: [
            {
              id: "x",
              source: "missing",
              target: "missing",
              evidence: { source: "x", status: "observed" },
            },
          ],
        },
        warnings: [],
        variant: null,
        variantDescription: "",
        version: "original",
        cloud: "azure",
        morphType: "cloud",
        failureType: "node",
        failureValue: "",
      }),
    ),
  );
  await expect(page.getByRole("alert")).toContainText("invalid graph");
  await upload(Buffer.alloc(5 * 1024 * 1024 + 1));
  await expect(page.getByRole("alert")).toContainText("larger than 5 MB");
  await expect(page.getByRole("textbox", { name: "Description" })).toHaveValue("unsaved work");
  const hostile = '<img src=x onerror="window.injected=true">';
  await upload(
    Buffer.from(
      JSON.stringify({
        formatVersion: 1,
        terraform: hostile,
        original: {
          nodes: [
            {
              id: "__proto__",
              name: hostile,
              kind: "service",
              provider: "aws",
              region: null,
              evidence: { source: "input", status: "observed" },
            },
          ],
          connections: [],
        },
        warnings: [hostile],
        variant: null,
        variantDescription: "",
        version: "original",
        cloud: "azure",
        morphType: "cloud",
        failureType: "node",
        failureValue: "",
      }),
    ),
  );
  await expect(page.getByText("Design opened.")).toBeVisible();
  await expect(page.getByText(hostile).first()).toBeVisible();
  expect(await page.locator("img").count()).toBe(0);
  expect(await page.evaluate(() => "injected" in window)).toBe(false);
  expect(dialogs).toContain("Discard unsaved work and open this design?");
  await expect(tools(page)).toBeVisible();
});

test("captures Terraform, compares a cloud morph and explains a failure", async ({
  page,
}, testInfo) => {
  await page.goto("/");
  await page.getByLabel("Terraform").fill(`provider "aws" {
  region = "us-east-1"
}
module "unexpanded" {
  source = "./module"
}
resource "aws_lambda_function" "application" {
  role = aws_iam_role.application.arn
}
resource "aws_iam_role" "application" {}
resource "aws_cloudwatch_metric_alarm" "alarm" {}
`);
  await page.getByRole("button", { name: "Capture Terraform" }).click();
  await expect(page.getByText(/Capture complete. Request ID:/)).toBeVisible();
  await expect(page.getByText(/module block was not expanded/)).toBeVisible();
  await page.getByRole("button", { name: "Morph graph" }).click();
  await expect(page.getByText(/Morph complete. Request ID:/)).toBeVisible();
  await expect(page.getByText(/New version: Cloud morph · AZURE/)).toBeVisible();
  await page.getByLabel("Cloud", { exact: true }).selectOption("gcp");
  await expect(page.getByText(/New version: Cloud morph · AZURE/)).toBeVisible();
  await expect(page.locator('.react-flow__node[data-id="aws_iam_role.application"]')).toContainText(
    "Works With Changes",
  );
  await expect(page.locator('.react-flow__node[data-id="aws_iam_role.application"]')).toContainText(
    /azurerm_user_assigned_identity|Azurerm User Assigned Identity/,
  );
  await expect(
    page.locator('.react-flow__node[data-id="aws_cloudwatch_metric_alarm.alarm"]'),
  ).toContainText("Unsupported");
  await page.getByLabel("Original", { exact: true }).check();
  await expect(
    page.locator('.react-flow__node[data-id="aws_lambda_function.application"]'),
  ).toContainText("aws_lambda_function");
  await page.getByLabel("New version").check();
  await expect(
    page.locator('.react-flow__node[data-id="aws_lambda_function.application"]'),
  ).toContainText("azurerm_linux_function_app");
  await page.getByLabel("Component", { exact: true }).selectOption("aws_iam_role.application");
  await page.getByRole("button", { name: "Test failure" }).click();
  await expect(page.getByText(/Stress test complete. Request ID:/)).toBeVisible();
  await expect(
    page.locator('.react-flow__node[data-id="aws_lambda_function.application"]'),
  ).toContainText("Failed");
  await page.getByText("View the same graph as tables").click();
  const component = page
    .getByRole("table", { name: "Components" })
    .getByRole("button", { name: "application" })
    .first();
  await component.focus();
  await page.keyboard.press("Enter");
  await expect(page.getByText(/Failure path:/)).toBeVisible();
  await expect(page.getByText("Differences", { exact: true })).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath("studio-failure.png"), fullPage: true });
  await testInfo.attach("studio-failure", {
    path: testInfo.outputPath("studio-failure.png"),
    contentType: "image/png",
  });
  await page.getByLabel("Fail a").selectOption("region");
  await expect(page.getByText(/Failure path:/)).toHaveCount(0);
  await expect(page.getByText(/affected;.*unaffected/)).toHaveCount(0);
});

test("invalid Terraform keeps the input and can be retried", async ({ page }) => {
  await page.goto("/");
  const input = page.getByRole("textbox", { name: "Terraform" });
  await input.fill('resource "aws_instance" "broken" {');
  await page.getByRole("button", { name: "Show my system" }).click();
  await expect(page.getByRole("alert").first()).toBeVisible();
  await page.getByText("Details", { exact: true }).click();
  await expect(page.getByText(/Request ID:/)).toBeVisible();
  await expect(input).toHaveValue('resource "aws_instance" "broken" {');
  await page.getByRole("button", { name: "Web shop on AWS" }).click();
  await expect(page.getByRole("navigation", { name: "System tools" })).toBeVisible();
});

test("exports the displayed cloud variant and original from the real server", async ({
  page,
}, testInfo) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Load example" }).click();
  await page.getByRole("button", { name: "Capture Terraform" }).click();
  await expect(page.getByText(/Capture complete. Request ID:/)).toBeVisible();
  await expect(page.getByText("6 of 6 components")).toBeVisible();
  const expectFitted = async () => {
    await expect(async () => {
      const bounds = await page.locator(".graph-canvas").boundingBox();
      expect(bounds).not.toBeNull();
      if (!bounds) throw new Error("Graph canvas has no bounds");
      for (const node of await page.locator(".react-flow__node").all()) {
        const box = await node.boundingBox();
        expect(box).not.toBeNull();
        if (!box) throw new Error("Graph node has no bounds");
        expect(box.x).toBeGreaterThanOrEqual(bounds.x);
        expect(box.x + box.width).toBeLessThanOrEqual(bounds.x + bounds.width);
        expect(box.y).toBeGreaterThanOrEqual(bounds.y);
        expect(box.y + box.height).toBeLessThanOrEqual(bounds.y + bounds.height);
      }
    }).toPass();
  };
  await expectFitted();
  await page.getByRole("button", { name: "Morph graph" }).click();
  await expect(page.getByText(/Morph complete. Request ID:/)).toBeVisible();
  await expectFitted();
  const canvas = await page.locator(".graph-canvas").boundingBox();
  expect(canvas).not.toBeNull();
  expect((canvas?.y ?? 0) + (canvas?.height ?? 0)).toBeLessThanOrEqual(720);
  await page.getByRole("button", { name: "Export shown graph" }).click();
  await expect(page.getByText(/Export complete. Request ID:/)).toBeVisible();
  const ship = page.getByRole("region", { name: "Ship" });
  await expect(ship.getByText(/TODO: configure required settings/).first()).toBeVisible();
  await expect(ship.getByRole("region", { name: "main.tf" })).toContainText("azurerm_");
  await expect(ship.getByRole("region", { name: "decision.md" })).toBeVisible();
  const download = page.waitForEvent("download");
  await ship.getByRole("button", { name: "Download main.tf" }).click();
  expect((await download).suggestedFilename()).toBe("main.tf");
  await page.screenshot({ path: testInfo.outputPath("studio-ship.png"), fullPage: true });
  await testInfo.attach("studio-ship", {
    path: testInfo.outputPath("studio-ship.png"),
    contentType: "image/png",
  });
  await page.getByLabel("Original", { exact: true }).check();
  await expect(ship.getByRole("region", { name: "main.tf" })).toHaveCount(0);
  await page.getByRole("button", { name: "Export shown graph" }).click();
  await expect(ship.getByRole("region", { name: "main.tf" })).toContainText("aws_ecs_service");
});

test("agent-ready morph and location failures use the captured graph", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Load example" }).click();
  await page.getByRole("button", { name: "Capture Terraform" }).click();
  await expect(page.getByText(/Capture complete./)).toBeVisible();
  await page.getByLabel("Change", { exact: true }).selectOption("agent-ready");
  await page.getByRole("button", { name: "Morph graph" }).click();
  await expect(page.getByText(/Morph complete./)).toBeVisible();
  await expect(
    page.locator(".react-flow__node").filter({ hasText: "Agent runtime" }),
  ).toContainText("Added");
  await expect(page.getByRole("option", { name: "Zone" })).toBeDisabled();
  await expect(page.getByText(/Zone failures need zone information/)).toBeVisible();
  await page.getByLabel("Fail a").selectOption("region");
  await page.getByLabel("Region name").fill("us-east-1");
  await page.getByRole("button", { name: "Test failure" }).click();
  await expect(page.getByText(/Stress test complete./)).toBeVisible();
  await expect(
    page.locator(".react-flow__node").filter({ hasText: "Agent runtime" }),
  ).toContainText("Unknown location");
});

test("the Studio workflow fits 320px in dark mode", async ({ page }, testInfo) => {
  await page.setViewportSize({ width: 320, height: 800 });
  await page.emulateMedia({ colorScheme: "dark" });
  await page.goto("/");
  await page.getByRole("button", { name: "Load example" }).click();
  await page.getByRole("button", { name: "Capture Terraform" }).click();
  await expect(page.getByText(/Capture complete./)).toBeVisible();
  await page.getByRole("button", { name: "Morph graph" }).click();
  await expect(page.getByText(/Morph complete./)).toBeVisible();
  await page.getByRole("button", { name: "What changed" }).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: "Changed components" })).toBeVisible();
  await page.getByRole("button", { name: "Test failure" }).click();
  await expect(page.getByText(/Stress test complete./)).toBeVisible();
  await page.getByRole("button", { name: "Export shown graph" }).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByText(/Export complete. Request ID:/)).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(
    true,
  );
  await page.getByRole("heading", { name: "What changed" }).scrollIntoViewIfNeeded();
  await page.screenshot({ path: testInfo.outputPath("studio-dark-320.png") });
  await testInfo.attach("studio-dark-320", {
    path: testInfo.outputPath("studio-dark-320.png"),
    contentType: "image/png",
  });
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

test("a phone opens the web shop with its first parts below the menu", async ({
  page,
}, testInfo) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await page.getByRole("button", { name: "Web shop on AWS" }).click();
  const dock = page.getByRole("navigation", { name: "System tools" });
  const nodes = page.locator(".react-flow__node");
  await expect(nodes).toHaveCount(6);
  await expect(async () => {
    const menu = await page.getByRole("button", { name: "Archmorph menu" }).boundingBox();
    const tools = await dock.boundingBox();
    if (!menu || !tools) throw new Error("The menu has no bounds");
    const boxes = await Promise.all((await nodes.all()).map((node) => node.boundingBox()));
    const top = Math.min(...boxes.map((box) => box?.y ?? Number.POSITIVE_INFINITY));
    for (const box of boxes) {
      if (!box) throw new Error("A part has no bounds");
      expect(box.x).toBeGreaterThanOrEqual(0);
      expect(box.x + box.width).toBeLessThanOrEqual(390);
      if (box.y !== top) continue;
      expect(box.y).toBeGreaterThanOrEqual(
        Math.max(menu.y + menu.height, tools.y + tools.height) + 8,
      );
      expect(box.y + box.height).toBeLessThanOrEqual(844);
    }
  }).toPass();
  await page.screenshot({ path: testInfo.outputPath("phone-canvas.png") });

  await page.getByRole("button", { name: "Test", exact: true }).click();
  await page.getByLabel("Component", { exact: true }).selectOption("aws_db_instance.orders");
  await page.getByRole("button", { name: "Test failure" }).click();
  await expect(page.getByText("Stress test complete.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Zoom to fit" })).toBeHidden();
  const panel = page.getByRole("complementary", { name: "test panel" });
  await expect(async () => {
    const tools = await dock.boundingBox();
    const sheet = await panel.boundingBox();
    if (!tools || !sheet) throw new Error("The dock or panel has no bounds");
    expect(tools.y).toBeLessThan(sheet.y);
    for (const id of ["aws_db_instance.orders", "aws_ecs_service.shop"]) {
      const box = await page.locator(`.react-flow__node[data-id="${id}"]`).boundingBox();
      if (!box) throw new Error("A stopped part has no bounds");
      expect(box.y).toBeGreaterThanOrEqual(tools.y + tools.height);
      expect(box.y + box.height).toBeLessThanOrEqual(sheet.y);
    }
  }).toPass();
  await page.screenshot({ path: testInfo.outputPath("phone-test.png") });
});
