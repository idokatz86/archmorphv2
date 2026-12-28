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
  await page.screenshot({ path: testInfo.outputPath("capture-mobile.png") });
  await testInfo.attach("capture-mobile", {
    path: testInfo.outputPath("capture-mobile.png"),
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
  await page.reload();
  await page.getByLabel("Open design").setInputFiles({
    name: "design.json",
    mimeType: "application/json",
    buffer: Buffer.from(JSON.stringify({ ...saved, terraform: 'resource "aws_s3_bucket" "x" {}' })),
  });
  await expect(page.getByText("Design opened.")).toBeVisible();
  await openMenuItem(page, "Start from other text");
  await expect(page.getByRole("textbox", { name: "Terraform" })).toHaveValue("");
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
  await expect(page.getByRole("heading", { name: "Changed components" })).toBeVisible();
  await expect(page.getByRole("button", { name: "What changed" })).toHaveCount(0);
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
  await expect(page.getByRole("heading", { name: "Changed components" })).toBeVisible();
  await createNewVersion(page);
  await tools(page).getByRole("button", { name: "Compare" }).click();
  await expect(page.getByRole("heading", { name: "Changed components" })).toBeVisible();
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
  await page.getByRole("textbox", { name: "Terraform" }).fill(`provider "aws" {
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
  await expect(page.getByText("Reading this as Terraform.")).toBeVisible();
  await page.getByRole("button", { name: "Show my system" }).click();
  await page.getByRole("button", { name: /to check$/ }).click();
  await expect(page.getByText(/module block was not expanded/)).toBeVisible();
  await createNewVersion(page);
  await expect(page.getByText("New version: Cloud morph · AZURE")).toBeVisible();
  await page.getByLabel("Cloud", { exact: true }).selectOption("gcp");
  await expect(page.getByText("New version: Cloud morph · AZURE")).toBeVisible();
  await expect(node(page, "aws_iam_role.application").locator(".verdict-badge")).toHaveText(
    "Check",
  );
  await expect(
    node(page, "aws_cloudwatch_metric_alarm.alarm").locator(".verdict-badge"),
  ).toHaveText("Unsupported");
  const kindOf = async (id: string) => {
    await node(page, id).click();
    return page.locator(".node-details");
  };
  await expect(await kindOf("aws_iam_role.application")).toContainText(
    "azurerm_user_assigned_identity",
  );
  await versions(page).getByRole("button", { name: "Original" }).click();
  await expect(await kindOf("aws_lambda_function.application")).toContainText(
    "aws_lambda_function",
  );
  await versions(page).getByRole("button", { name: "New version" }).click();
  await expect(await kindOf("aws_lambda_function.application")).toContainText(
    "azurerm_linux_function_app",
  );
  await tools(page).getByRole("button", { name: "Test" }).click();
  await page.getByLabel("Component", { exact: true }).selectOption("aws_iam_role.application");
  await page.getByRole("button", { name: "Test failure" }).click();
  await expect(page.getByText("Stress test complete.")).toBeVisible();
  await expect(node(page, "aws_lambda_function.application").locator(".graph-node")).toHaveClass(
    /impact-failed/,
  );
  await openMenuItem(page, "View as a list");
  const component = page
    .getByRole("list", { name: "Components" })
    .getByRole("listitem")
    .filter({ hasText: "azurerm_linux_function_app" })
    .getByRole("button", { name: "Application" });
  await component.focus();
  await page.keyboard.press("Enter");
  await expect(page.getByText(/Failure path:/)).toBeVisible();
  await expect(page.getByText("Differences", { exact: true })).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath("studio-failure.png") });
  await testInfo.attach("studio-failure", {
    path: testInfo.outputPath("studio-failure.png"),
    contentType: "image/png",
  });
  await tools(page).getByRole("button", { name: "Test" }).click();
  await page.getByLabel("Fail a").selectOption("region");
  await expect(
    node(page, "aws_lambda_function.application").locator(".graph-node"),
  ).not.toHaveClass(/impact-failed/);
  await expect(page.getByText(/affected;.*unaffected/)).toHaveCount(0);
});

test("invalid Terraform keeps the input and can be retried", async ({ page }) => {
  await page.goto("/");
  const input = page.getByRole("textbox", { name: "Terraform" });
  await input.fill('resource "aws_instance" "broken" {');
  await page.getByRole("button", { name: "Show my system" }).click();
  const alert = page.locator(".capture-request-error");
  await expect(alert).toHaveAttribute("role", "alert");
  await expect(alert).toContainText("Line 1:");
  await expect(alert).not.toContainText("main.tf");
  await expect(alert).toHaveCSS("color", "rgb(185, 45, 26)");
  await expect(alert.locator("svg")).toBeVisible();
  const box = await input.boundingBox();
  const message = await alert.boundingBox();
  const examples = await page.getByRole("button", { name: "Web shop on AWS" }).boundingBox();
  expect(box && message && examples).toBeTruthy();
  if (box && message && examples) {
    expect(message.y).toBeGreaterThan(box.y + box.height);
    expect(message.y + message.height).toBeLessThan(examples.y);
  }
  await page.getByText("Details", { exact: true }).click();
  await expect(page.getByText(/Request ID:/)).toBeVisible();
  await expect(input).toHaveValue('resource "aws_instance" "broken" {');
  await page.getByRole("button", { name: "Web shop on AWS" }).click();
  await expect(page.getByRole("navigation", { name: "System tools" })).toBeVisible();
});

test("exports the displayed cloud variant and original from the real server", async ({
  page,
}, testInfo) => {
  await showWebShop(page);
  await expect(page.locator(".react-flow__node")).toHaveCount(6);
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
  await createNewVersion(page);
  await expectFitted();
  const canvas = await page.locator(".graph-canvas").boundingBox();
  expect(canvas).not.toBeNull();
  expect((canvas?.y ?? 0) + (canvas?.height ?? 0)).toBeLessThanOrEqual(720);
  await page.getByRole("button", { name: "Export", exact: true }).click();
  await page.getByRole("button", { name: "Export shown graph" }).click();
  await expect(page.getByText("Export complete.")).toBeVisible();
  const ship = page.getByRole("region", { name: "Export" });
  await expect(ship.getByText(/TODO: configure required settings/).first()).toBeVisible();
  await expect(ship.getByRole("region", { name: "main.tf" })).toContainText("azurerm_");
  await expect(ship.getByRole("region", { name: "decision.md" })).toBeVisible();
  const download = page.waitForEvent("download");
  await ship.getByRole("button", { name: "Download main.tf" }).click();
  expect((await download).suggestedFilename()).toBe("main.tf");
  await page.screenshot({ path: testInfo.outputPath("studio-ship.png") });
  await testInfo.attach("studio-ship", {
    path: testInfo.outputPath("studio-ship.png"),
    contentType: "image/png",
  });
  await versions(page).getByRole("button", { name: "Original" }).click();
  await expect(ship.getByRole("region", { name: "main.tf" })).toHaveCount(0);
  await page.getByRole("button", { name: "Export shown graph" }).click();
  await expect(ship.getByRole("region", { name: "main.tf" })).toContainText("aws_ecs_service");
});

test("agent-ready morph and location failures use the captured graph", async ({ page }) => {
  await showWebShop(page);
  await tools(page).getByRole("button", { name: "Change" }).click();
  await page.getByLabel("Change", { exact: true }).selectOption("agent-ready");
  await page.getByRole("button", { name: "Create new version" }).click();
  await expect(page.getByText("Morph complete.")).toBeVisible();
  const runtime = page.locator(".react-flow__node").filter({ hasText: "Agent runtime" });
  await expect(runtime).toContainText("Added");
  await tools(page).getByRole("button", { name: "Test" }).click();
  await expect(page.getByRole("option", { name: "Zone" })).toBeDisabled();
  await expect(page.getByText(/Zone failures need zone information/)).toBeVisible();
  await page.getByLabel("Fail a").selectOption("region");
  await page.getByLabel("Region name").fill("us-east-1");
  await page.getByRole("button", { name: "Test failure" }).click();
  await expect(page.getByText("Stress test complete.")).toBeVisible();
  await expect(runtime).toContainText("Unknown location");
});

test("the Studio workflow fits 320px", async ({ page }, testInfo) => {
  await page.setViewportSize({ width: 320, height: 800 });
  await showWebShop(page);
  await createNewVersion(page);
  await tools(page).getByRole("button", { name: "Compare" }).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: "Changed components" })).toBeVisible();
  await tools(page).getByRole("button", { name: "Test" }).click();
  await page.getByRole("button", { name: "Test failure" }).click();
  await expect(page.getByText("Stress test complete.")).toBeVisible();
  await page.getByRole("button", { name: "Export", exact: true }).focus();
  await page.keyboard.press("Enter");
  await page.getByRole("button", { name: "Export shown graph" }).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByText("Export complete.")).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(
    true,
  );
  await page.screenshot({ path: testInfo.outputPath("studio-320.png") });
  await testInfo.attach("studio-320", {
    path: testInfo.outputPath("studio-320.png"),
    contentType: "image/png",
  });
});

test("a long picture name does not scroll sideways at 320 pixels", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 800 });
  await page.goto("/");
  const name = `${"architecture_diagram_".repeat(11)}final.png`;
  expect(name.length).toBeLessThanOrEqual(255);
  await page.getByLabel("Add a picture").setInputFiles({
    name,
    mimeType: "image/png",
    buffer: await readFile("../evals/live/cases/azure-claims.png"),
  });
  await expect(page.getByText("Reading this as a picture.")).toBeVisible();
  await expect(page.locator(".capture-preview figcaption")).toHaveText(name);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(
    true,
  );
  const box = page.locator(".capture-box");
  expect(await box.evaluate((element) => element.scrollWidth <= element.clientWidth)).toBe(true);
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

test("the page is light on a dark system, and dark only when chosen", async ({
  page,
}, testInfo) => {
  const background = () =>
    page.locator("body").evaluate((body) => {
      const [red, green, blue] = (getComputedStyle(body).backgroundColor.match(/\d+/g) ?? []).map(
        Number,
      );
      return (red ?? 255) + (green ?? 255) + (blue ?? 255);
    });
  await page.goto("/");
  const light = await background();
  await page.emulateMedia({ colorScheme: "dark" });
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  expect(await background()).toBe(light);
  await page.getByRole("button", { name: "Web shop on AWS" }).click();
  const canvas = page.locator(".react-flow");
  await expect(canvas).toHaveCSS("background-color", "rgba(0, 0, 0, 0)");
  await page.goto("/");
  await page.locator("html").evaluate((html) => html.setAttribute("data-theme", "dark"));
  expect(await background()).toBeLessThan(3 * 64);
  await page.screenshot({ path: testInfo.outputPath("home-dark.png"), fullPage: true });
  await page.getByRole("button", { name: "Web shop on AWS" }).click();
  await expect(tools(page)).toBeVisible();
  expect(await background()).toBeLessThan(3 * 64);
  await page.screenshot({ path: testInfo.outputPath("canvas-dark.png") });
});

test("the web shop graph supports mouse selection, search, and its list", async ({ page }) => {
  await showWebShop(page);
  await page.getByRole("button", { name: "Zoom to fit" }).click();
  await node(page, "aws_ecs_service.shop").click();
  await expect(page.getByRole("heading", { level: 3, name: "shop" })).toBeVisible();
  await expect(page.getByText(/Evidence: Observed —/)).toBeVisible();
  await expect(page.getByRole("heading", { level: 4, name: "Depends on" })).toBeVisible();

  await tools(page).getByRole("button", { name: "Search" }).click();
  await expect(page.getByLabel("Search by name or kind")).toBeFocused();
  await page.getByLabel("Search by name or kind").fill("orders");
  await expect(page.getByText("2 of 6 components")).toBeVisible();
  await page.getByLabel("Search by name or kind").fill("aws_db_instance");
  await expect(page.getByText("1 of 6 components")).toBeVisible();
  await expect(page.locator(".react-flow__node")).toHaveCount(1);
  await expect(page.locator(".react-flow__node")).toContainText(/orders/i);
  await page.getByLabel("Search by name or kind").fill("");

  await openMenuItem(page, "View as a list");
  await expect(page.getByRole("list", { name: "Components" })).toBeVisible();
  await expect(page.getByRole("list", { name: "Connections" })).toBeVisible();
});

test("the graph list can select a component using the keyboard", async ({ page }, testInfo) => {
  await showWebShop(page);
  await page.getByRole("button", { name: "Archmorph menu" }).focus();
  await page.keyboard.press("Enter");
  await page.getByRole("button", { name: "View as a list" }).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: "Components and connections" })).toBeFocused();
  const component = page.getByRole("button", { name: "Orders", exact: true });
  await component.focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { level: 3, name: "orders" })).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath("graph-selection.png") });
  await page.getByRole("button", { name: "Archmorph menu" }).focus();
  await page.keyboard.press("Enter");
  await page.getByRole("button", { name: "View as a list" }).focus();
  await page.keyboard.press("Enter");
  await expect(component).toHaveAttribute("aria-pressed", "true");
});

test("canvas nodes support keyboard selection and deselection", async ({ page }) => {
  await showWebShop(page);
  await node(page, "aws_ecs_service.shop").focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { level: 3, name: "shop" })).toBeVisible();
  await node(page, "aws_db_instance.orders").focus();
  await page.keyboard.press("Space");
  await expect(page.getByRole("heading", { level: 3, name: "orders" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.locator(".node-details")).toHaveCount(0);
});

test("arrow keys move between parts and Enter opens the focused part", async ({ page }) => {
  await showWebShop(page);
  const start = node(page, "aws_ecs_service.shop");
  await start.focus();
  const before = await start.boundingBox();
  await page.keyboard.press("ArrowRight");
  const focused = page.locator(".react-flow__node:focus");
  await expect(focused).toHaveCount(1);
  const id = await focused.getAttribute("data-id");
  expect(id).not.toBe("aws_ecs_service.shop");
  expect((await focused.boundingBox())?.x).toBeGreaterThan(before?.x ?? 0);
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { level: 3, name: id?.split(".")[1] })).toBeVisible();
});

test("Escape after opening a part from a test result returns to the Test button", async ({
  page,
}) => {
  await showWebShop(page);
  const testButton = tools(page).getByRole("button", { name: "Test" });
  await testButton.focus();
  await page.keyboard.press("Enter");
  await page.getByRole("button", { name: "Test failure" }).click();
  const result = page.getByRole("listitem").getByRole("button").first();
  await result.focus();
  await page.keyboard.press("Enter");
  await expect(page.locator(".node-details")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.locator(".node-details")).toHaveCount(0);
  await expect(testButton).toBeFocused();
});

test("crossing 700 pixels shows the first or the selected part again", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  await showWebShop(page);
  const canvas = page.locator(".graph-canvas");
  const expectInside = async (id: string) => {
    await expect(async () => {
      const bounds = await canvas.boundingBox();
      const box = await node(page, id).boundingBox();
      if (!bounds || !box) throw new Error("Missing bounds");
      expect(box.x).toBeGreaterThanOrEqual(bounds.x);
      expect(box.y).toBeGreaterThanOrEqual(bounds.y);
      expect(box.x + box.width).toBeLessThanOrEqual(bounds.x + bounds.width);
      expect(box.y + box.height).toBeLessThanOrEqual(bounds.y + bounds.height);
    }).toPass();
  };
  const first = await page.locator(".react-flow__node").first().getAttribute("data-id");
  await page.setViewportSize({ width: 390, height: 844 });
  await expectInside(first as string);
  await page.setViewportSize({ width: 1280, height: 800 });
  await expectInside(first as string);
  await node(page, "aws_db_instance.orders").click();
  await page.setViewportSize({ width: 390, height: 844 });
  await expectInside("aws_db_instance.orders");
  await page.setViewportSize({ width: 1280, height: 800 });
  await expectInside("aws_db_instance.orders");
});

test("a long part name takes one line and ends with an ellipsis", async ({ page }) => {
  const name = `orders_${"very_long_name_".repeat(8)}end`;
  await page.goto("/");
  await page
    .getByRole("textbox", { name: "Terraform" })
    .fill(`resource "aws_sqs_queue" "${name}" {}\nresource "aws_lambda_function" "worker" {}\n`);
  await page.getByRole("button", { name: "Show my system" }).click();
  await expect(tools(page)).toBeVisible();
  const part = node(page, `aws_sqs_queue.${name}`);
  await expect(part).toHaveAttribute("aria-label", new RegExp(`^${name}, `));
  const title = part.locator(".graph-node-name");
  const style = await title.evaluate((element) => {
    const computed = getComputedStyle(element);
    return {
      lines: Math.round(
        element.getBoundingClientRect().height / Number.parseFloat(computed.lineHeight),
      ),
      clipped: element.scrollWidth > element.clientWidth,
      overflow: computed.textOverflow,
    };
  });
  expect(style).toEqual({ lines: 1, clipped: true, overflow: "ellipsis" });
  await part.click();
  await expect(page.getByRole("heading", { level: 3, name })).toBeVisible();
});

test("the saved message does not cover the zoom controls and can be closed", async ({ page }) => {
  await showWebShop(page);
  const message = page.locator(".design-file-message");
  for (const width of [1280, 760, 390, 320]) {
    await page.setViewportSize({ width, height: 800 });
    const download = page.waitForEvent("download");
    await page.getByRole("button", { name: "Archmorph menu" }).click();
    await page.locator(".menu-popover").getByRole("button", { name: "Save" }).click();
    await download;
    await expect(page.getByRole("status").filter({ hasText: "Design downloaded." })).toBeVisible();
    const box = await message.boundingBox();
    if (!box) throw new Error("Message has no bounds");
    for (const covered of [
      page.locator(".react-flow__controls"),
      tools(page),
      page.getByRole("button", { name: "Archmorph menu" }),
      page.locator(".workspace-actions"),
    ]) {
      const other = await covered.boundingBox();
      if (!other) continue;
      const overlaps =
        box.x < other.x + other.width &&
        other.x < box.x + box.width &&
        box.y < other.y + other.height &&
        other.y < box.y + box.height;
      expect(overlaps, `${width}px`).toBe(false);
    }
    expect(box.x + box.width).toBeLessThanOrEqual(width);
    await page.getByRole("button", { name: "Close message" }).click();
    await expect(message).toHaveCount(0);
  }
});

test("the graph fits a narrow canvas initially and after zooming", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 800 });
  await showWebShop(page);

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
  await expect(nodes).toHaveCount(6);
  await expectNodesInside();
  await page.getByRole("button", { name: "zoom out" }).click();
  await page.getByRole("button", { name: "Zoom to fit" }).click();
  await expectNodesInside();
  await page.getByRole("button", { name: "zoom in" }).click();
  await page.getByRole("button", { name: "Zoom to fit" }).click();
  await expectNodesInside();
});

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

test("the event pipeline moved to Azure keeps cards, list and comparison readable", async ({
  page,
}, testInfo) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Event pipeline on Google Cloud" }).click();
  await expect(tools(page)).toBeVisible();
  await createNewVersion(page);
  await expect(page.getByText("New version: Cloud morph · AZURE")).toBeVisible();

  const cards = page.locator(".react-flow__node .graph-node");
  await expect(cards.first()).toBeVisible();
  await expect(page.locator(".verdict-badge").filter({ hasText: "Check" }).first()).toBeVisible();
  await expect(page.getByText("Works With Changes")).toHaveCount(0);
  for (const card of await cards.all()) {
    const size = await card.boundingBox();
    expect(Math.round(size?.width ?? 0)).toBe(224);
    expect(Math.round(size?.height ?? 0)).toBe(80);
  }
  const checked = page.locator(".react-flow__node").filter({ hasText: "Check" }).first();
  await checked.click();
  await expect(page.locator(".node-details")).toContainText("Works With Changes");

  let failures = 1;
  await page.route("**/api/compare", async (route) => {
    if (failures-- > 0) {
      await route.fulfill({ status: 500, json: { detail: "Comparison failed." } });
    } else {
      await route.continue();
    }
  });
  await tools(page).getByRole("button", { name: "Compare" }).click();
  const comparison = page.getByRole("region", { name: "What changed" });
  await expect(comparison.getByRole("alert")).toContainText("Comparison failed.");
  await comparison.getByRole("button", { name: "Try comparison again" }).click();
  await expect(comparison.getByRole("heading", { name: "Changed components" })).toBeVisible();

  await page.setViewportSize({ width: 320, height: 800 });
  await openMenuItem(page, "View as a list");
  const components = page.getByRole("list", { name: "Components" });
  await expect(components).toBeVisible();
  await expect(
    page.getByRole("list", { name: "Connections" }).getByText("Processor needs Events"),
  ).toBeVisible();
  for (const row of await page.locator(".graph-list li").all()) {
    const size = await row.boundingBox();
    expect(size?.height ?? 0).toBeLessThan(120);
  }
  const panel = page.getByRole("complementary", { name: "Components and connections" });
  expect(await panel.evaluate((element) => element.scrollWidth <= element.clientWidth)).toBe(true);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(
    true,
  );
  await page.screenshot({ path: testInfo.outputPath("event-pipeline-list-320.png") });
});

test("an oversized description is kept in a saved design that opens", async ({ page }) => {
  const long = `A web shop ${"x".repeat(20_000)}`;
  await page.goto("/");
  await page.getByRole("textbox", { name: "Terraform" }).fill(long);
  await expect(page.getByText(/20,000 characters or fewer/)).toBeVisible();
  await page.getByRole("button", { name: "Web shop on AWS" }).click();
  await expect(tools(page)).toBeVisible();
  const downloadPromise = page.waitForEvent("download");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  const data = await readFile((await (await downloadPromise).path()) as string);
  expect(JSON.parse(data.toString()).description).toBe(long);
  await page.reload();
  await page
    .getByLabel("Open design")
    .setInputFiles({ name: "design.json", mimeType: "application/json", buffer: data });
  await expect(page.getByText("Design opened.")).toBeVisible();
  await expect(tools(page)).toBeVisible();
});

test("services show their real product icons and unknown parts a neutral one", async ({ page }) => {
  await page.goto("/");
  await page
    .getByRole("textbox")
    .fill(
      'resource "aws_sqs_queue" "orders" {}\nresource "aws_glue_job" "report" {}\nresource "random_id" "suffix" {}',
    );
  await page.getByRole("button", { name: "Show my system" }).click();
  const icon = node(page, "aws_sqs_queue.orders").locator("img");
  await expect(icon).toHaveAttribute("src", "/icons/aws/queue.svg");
  await expect
    .poll(() => icon.evaluate((image: HTMLImageElement) => image.naturalWidth))
    .toBeGreaterThan(0);
  await expect(node(page, "aws_glue_job.report").locator("img")).toHaveAttribute(
    "src",
    "/icons/aws/glue.svg",
  );
  await expect(node(page, "aws_glue_job.report")).toContainText("AWS Glue");
  await expect(node(page, "random_id.suffix").locator("img")).toHaveCount(0);
  await expect(node(page, "random_id.suffix").locator(".capability-tile svg")).toBeVisible();
});
