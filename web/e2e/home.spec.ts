import { readFile } from "node:fs/promises";
import { expect, type Page, test } from "@playwright/test";

const question = {
  failure: /^What stops if something fails\?/,
  compromise: /^What could an attacker reach\?/,
  traffic: /^What if traffic grows\?/,
};
const pickPart = (page: Page, name: string) =>
  page.getByRole("list", { name: "Parts" }).getByRole("button", { name, exact: true }).click();

test("saves, validates and restores test questions and inputs", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Web shop on AWS" }).click();
  await page.getByRole("button", { name: "Test", exact: true }).click();
  await page.getByRole("button", { name: question.failure }).click();
  await page.getByRole("button", { name: "Region us-east-1" }).click();
  await expect(
    page.getByRole("heading", { name: "If region us-east-1 goes down, 6 of 6 parts stop." }),
  ).toBeVisible();

  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  const legacy = JSON.parse((await readFile((await (await download).path()) as string)).toString());
  expect(legacy).toMatchObject({ failureType: "region", failureValue: "us-east-1" });
  delete legacy.question;
  delete legacy.multiplier;

  await page.getByRole("button", { name: "Clear" }).click();
  await page.getByRole("button", { name: question.traffic }).click();
  await page.getByLabel("Your own number").fill("3.5");
  await pickPart(page, "Shop");
  await expect(
    page.getByRole("heading", { name: /^If traffic to Shop grows 3\.5 times/ }),
  ).toBeVisible();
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
  await open(traffic);
  await page.getByRole("button", { name: "Test", exact: true }).click();
  await page.getByRole("button", { name: question.traffic }).click();
  await expect(page.getByLabel("Your own number")).toHaveValue("3.5");
  await pickPart(page, "Shop");
  await expect(
    page.getByRole("heading", { name: /^If traffic to Shop grows 3\.5 times/ }),
  ).toBeVisible();

  await open({ ...traffic, question: "invalid" });
  await expect(page.getByRole("alert")).toContainText("invalid data");
  await open({ ...traffic, failureType: "region" });
  await expect(page.getByRole("alert")).toContainText("invalid data");
  await open({ ...traffic, multiplier: 3 });
  await expect(page.getByRole("alert")).toContainText("invalid data");
  await open(legacy);
  const legacyDownload = page.waitForEvent("download");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  expect(
    JSON.parse((await readFile((await (await legacyDownload).path()) as string)).toString()),
  ).toMatchObject({ question: "failure", failureType: "region", failureValue: "us-east-1" });

  await page.getByRole("button", { name: "Test", exact: true }).click();
  await page.getByRole("button", { name: question.compromise }).click();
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
  await open(compromise);
  await page.getByRole("button", { name: "Test", exact: true }).click();
  await page.getByRole("button", { name: question.compromise }).click();
  await pickPart(page, "Shop");
  await expect(page.getByRole("heading", { name: /^If Shop is taken over/ })).toBeVisible();
});

test("wraps long test results and receiver buttons on narrow screens", async ({ page }) => {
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
        possible: [],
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
  await page.getByRole("button", { name: question.traffic }).click();
  await page.getByRole("list", { name: "Parts" }).getByRole("button").first().click();
  const stress = page.getByRole("complementary", { name: "test panel" });
  await expect(stress.getByRole("button", { name: /^Test from/ })).toBeVisible();
  expect(await stress.evaluate((element) => element.scrollWidth <= element.clientWidth)).toBe(true);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});

test("asks all three test questions against the server", async ({ page }, testInfo) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Web shop on AWS" }).click();
  await page.getByRole("button", { name: "Test", exact: true }).click();
  const panel = page.getByRole("complementary", { name: "test panel" });
  const shot = async (name: string) => {
    await page.screenshot({ path: testInfo.outputPath(`${name}.png`) });
    await testInfo.attach(name, {
      path: testInfo.outputPath(`${name}.png`),
      contentType: "image/png",
    });
  };

  await page.getByRole("button", { name: question.failure }).click();
  await node(page, "aws_db_instance.orders").click();
  await expect(
    panel.getByRole("heading", { name: "If Orders goes down, 2 of 6 parts stop." }),
  ).toBeVisible();
  await expect(panel.locator(".answer-count i")).toHaveCount(6);
  await expect(panel.getByText("Needs Orders")).toBeVisible();
  await expect(node(page, "aws_ecs_service.shop").locator(".part-tag")).toHaveText("Stops");
  await expect(node(page, "aws_db_instance.orders").locator(".part-tag")).toHaveText("Off");
  await expect(node(page, "aws_ecs_service.shop").locator(".graph-node")).toHaveClass(/impact-bad/);
  await expect(page.locator(".react-flow__edge.edge-hot")).toHaveCount(1);
  await expect(node(page, "aws_lb.front_door").locator(".graph-node")).toHaveClass(/impact-dimmed/);
  const shop = panel.getByRole("button", { name: /^Shop/ });
  await shop.click();
  await expect(shop).toHaveAttribute("aria-pressed", "true");
  await expect(node(page, "aws_ecs_service.shop").locator(".graph-node")).not.toHaveClass(
    /impact-dimmed/,
  );
  await expect(node(page, "aws_lb.front_door").locator(".graph-node")).toHaveClass(/impact-dimmed/);
  await shot("failure");

  await panel.getByRole("button", { name: "Clear" }).click();
  await page.getByRole("button", { name: question.compromise }).click();
  await pickPart(page, "Shop");
  await expect(
    panel.getByRole("heading", {
      name: "If Shop is taken over, an attacker could reach 3 other parts, and 3 of them hold something sensitive. We cannot tell for 1 more part.",
    }),
  ).toBeVisible();
  await expect(panel.getByRole("region", { name: "Holds something sensitive" })).toBeVisible();
  await panel.getByText("What this does not check").click();
  await expect(panel.getByText(/^Reach follows requests and needs/)).toBeVisible();
  await expect(node(page, "aws_ecs_service.shop").locator(".part-tag")).toHaveText("Taken over");
  await shot("compromise");

  await panel.getByRole("button", { name: "Clear" }).click();
  await page.getByRole("button", { name: question.traffic }).click();
  await panel.getByRole("button", { name: "5 times" }).click();
  await pickPart(page, "Front door");
  await expect(
    panel.getByRole("heading", { name: /^If traffic to Front door grows 5 times/ }),
  ).toBeVisible();
  await panel.getByText("What this does not check").click();
  await expect(panel.getByText(/multiplier is passed on unchanged/)).toBeVisible();
  // The shop only names the front door in depends_on, which says nothing about requests.
  await expect(panel.getByRole("region", { name: "May also receive this traffic" })).toHaveCount(0);
  await shot("traffic");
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
  await expect(page.getByText(/parts? moves? to Azure\./)).toBeVisible();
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
  await expect(page.getByText("Reading this as a description of what you have.")).toBeVisible();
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
    page.getByRole("heading", { level: 1, name: "What do you want to build?" }),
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
  const changed = page.getByRole("region", { name: "Changed", exact: true });
  await expect(
    page.getByRole("heading", { name: "The new version changes 6 parts." }),
  ).toBeVisible();
  await expect(page.getByRole("button", { name: "What changed" })).toHaveCount(0);
  const shopChange = changed.locator(".answer-line").filter({ hasText: "Shop" });
  const shopButton = shopChange.getByRole("button", { name: /^Shop\b/ });
  await expect(shopButton).toHaveClass(/\banswer-item\b/);
  await expect(shopButton).toContainText(" → ");
  await expect(shopChange.getByText(/aws_ecs_service.*azurerm/)).toBeHidden();
  await shopChange.getByText("Details", { exact: true }).click();
  await expect(shopChange.getByText(/aws_ecs_service.*azurerm/)).toBeVisible();
  expect(comparisons).toBe(1);
  await versions(page).getByRole("button", { name: "Original" }).click();
  await expect(versions(page).getByRole("button", { name: "Original" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await changed.getByRole("button", { name: /^Shop\b/ }).click();
  await expect(versions(page).getByRole("button", { name: "New version" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await expect(page.locator("#selected-node-title")).toHaveText("Shop");
  await tools(page).getByRole("button", { name: "Test" }).click();
  await page.getByRole("button", { name: question.failure }).click();
  await pickPart(page, "Shop");
  await expect(page.getByRole("heading", { name: /^If Shop goes down/ })).toBeVisible();
  await page.getByRole("button", { name: "Export", exact: true }).click();
  await page.getByRole("button", { name: "Create files" }).click();
  await expect(page.getByRole("button", { name: "Download all" })).toBeVisible();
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
  await expect(page.getByRole("heading", { name: "What do you want to know?" })).toBeVisible();
  await expect(page.getByRole("heading", { name: /^If Shop goes down/ })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Download all" })).toHaveCount(0);
  await tools(page).getByRole("button", { name: "Change" }).click();
  await expect(page.getByText("6 of 6 parts move to Azure.")).toBeVisible();
  await tools(page).getByRole("button", { name: "Compare" }).click();
  await expect(page.getByRole("region", { name: "Changed", exact: true })).toBeVisible();
  await createNewVersion(page);
  await tools(page).getByRole("button", { name: "Compare" }).click();
  await expect(page.getByRole("region", { name: "Changed", exact: true })).toBeVisible();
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
  await expect(page.getByRole("alert")).toContainText("invalid system");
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

test("captures Terraform, moves it to another cloud and explains a failure", async ({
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
  const moved = "2 of 3 parts move to Azure. 1 has no match.";
  await expect(page.getByText(moved)).toBeVisible();
  const groups = page.locator(".change-summary .answer-group h4");
  await expect(groups).toHaveText(["No match", "Needs changes"]);
  await expect(page.getByText(/Azure Functions needs one trigger per function/)).toBeVisible();
  await page.getByLabel("Cloud", { exact: true }).selectOption("gcp");
  await expect(page.getByText(moved)).toBeVisible();
  await expect(node(page, "aws_iam_role.application").locator(".verdict-badge")).toHaveText(
    "Check",
  );
  await expect(
    node(page, "aws_cloudwatch_metric_alarm.alarm").locator(".verdict-badge"),
  ).toHaveText("No match");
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
  await page.getByRole("button", { name: question.failure }).click();
  await node(page, "aws_iam_role.application").click();
  await expect(
    page.getByRole("heading", { name: "If Application goes down, 2 of 3 parts stop." }),
  ).toBeVisible();
  await expect(node(page, "aws_lambda_function.application").locator(".graph-node")).toHaveClass(
    /impact-bad/,
  );
  await openMenuItem(page, "View as a list");
  const component = page
    .getByRole("list", { name: "Components" })
    .getByRole("listitem")
    .filter({ hasText: "Azure Functions" })
    .getByRole("button", { name: "Application" });
  await component.focus();
  await page.keyboard.press("Enter");
  await expect(page.locator(".node-details")).toContainText("Stops: Needs Application.");
  await expect(page.locator(".node-details")).toContainText("When it moves");
  await page.screenshot({ path: testInfo.outputPath("studio-failure.png") });
  await testInfo.attach("studio-failure", {
    path: testInfo.outputPath("studio-failure.png"),
    contentType: "image/png",
  });
  await tools(page).getByRole("button", { name: "Test" }).click();
  await page.getByRole("button", { name: "Clear" }).click();
  await expect(
    node(page, "aws_lambda_function.application").locator(".graph-node"),
  ).not.toHaveClass(/impact-bad/);
  await expect(page.getByRole("heading", { name: /goes down/ })).toHaveCount(0);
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
  await page.getByRole("button", { name: "Create files" }).click();
  const ship = page.getByRole("region", { name: "Files to build from" });
  await expect(ship.getByText(/starting point to review, not ready to deploy/)).toBeVisible();
  await expect(ship.getByText(/^\d+ decisions? (is|are) open\./)).toBeVisible();
  const file = (name: string) =>
    ship
      .locator("details.export-file")
      .filter({ has: page.locator("summary", { hasText: new RegExp(`^${name}`) }) });
  await expect(file("decision.md")).toBeVisible();
  await expect(ship.getByRole("button", { name: "Download main.tf" })).toBeHidden();
  await file("main.tf").locator("summary").click();
  await expect(file("main.tf")).toContainText("azurerm_");
  const download = page.waitForEvent("download");
  await ship.getByRole("button", { name: "Download main.tf" }).click();
  expect((await download).suggestedFilename()).toBe("main.tf");
  await page.screenshot({ path: testInfo.outputPath("studio-ship.png") });
  await testInfo.attach("studio-ship", {
    path: testInfo.outputPath("studio-ship.png"),
    contentType: "image/png",
  });
  await versions(page).getByRole("button", { name: "Original" }).click();
  await expect(file("main.tf")).toHaveCount(0);
  await page.getByRole("button", { name: "Create files" }).click();
  await expect(file("main.tf")).toContainText("aws_ecs_service");
});

test("making it ready for AI agents explains each added part, and region failures use it", async ({
  page,
}) => {
  await showWebShop(page);
  await tools(page).getByRole("button", { name: "Change" }).click();
  await page.getByRole("button", { name: /^Make it ready for AI agents/ }).click();
  await page.getByRole("button", { name: "Create new version" }).click();
  // The parts are products of the cloud that the design is in.
  await expect(page.getByLabel("Cloud for the new parts")).toHaveValue("aws");
  await expect(page.getByText("6 parts are added to make it ready for AI agents.")).toBeVisible();
  const covered = page.getByRole("region", { name: "Covered without a new part" });
  await expect(covered).toContainText("Isolated code execution");
  const runtime = page.locator(".react-flow__node").filter({ hasText: "Agent workspace" });
  await expect(runtime).toContainText("Added");

  // Agents reach nothing until the person says so.
  await page.getByText("What may the agents use? Choose").click();
  await page.getByLabel("Orders", { exact: true }).selectOption("write");
  await page.getByRole("button", { name: "Save what agents may use" }).click();
  await expect(page.getByText(/You let the agents use 1 of your parts/)).toBeVisible();
  await expect(page.getByLabel("Orders", { exact: true })).toHaveValue("write");
  await expect(
    page.getByRole("img", { name: /connection from Human approval to Orders/ }),
  ).toBeAttached();
  // The choice belongs to this version, so it is not there for another kind of change.
  await page.getByRole("button", { name: /^Move to another cloud/ }).click();
  await expect(page.getByText(/What may the agents use/)).toBeHidden();
  await page.getByRole("button", { name: /^Make it ready for AI agents/ }).click();
  await expect(page.getByText(/What may the agents use/)).toBeVisible();
  await tools(page).getByRole("button", { name: "Test" }).click();
  await page.getByRole("button", { name: question.failure }).click();
  await expect(page.getByRole("list", { name: "Zones" })).toHaveCount(0);
  await page.getByRole("button", { name: "Region us-east-1" }).click();
  await expect(page.getByRole("region", { name: "Unknown location" })).toBeVisible();
  // The agents may change the orders, so losing the region of the orders reaches them.
  await expect(runtime).toContainText("Weakened");
  await expect(page.locator(".react-flow__node").filter({ hasText: "Agent memory" })).toContainText(
    "Unknown location",
  );

  // Another design starts in its own cloud, also when this kind of change is still chosen.
  page.once("dialog", (dialog) => dialog.accept());
  await page.getByRole("button", { name: "Archmorph menu" }).click();
  await page.getByRole("button", { name: "New", exact: true }).click();
  await page.getByRole("button", { name: "Claims system on Azure" }).click();
  await tools(page).getByRole("button", { name: "Change" }).click();
  await expect(page.getByLabel("Cloud for the new parts")).toHaveValue("azure");
});

test("the Studio workflow fits 320px", async ({ page }, testInfo) => {
  await page.setViewportSize({ width: 320, height: 800 });
  await showWebShop(page);
  await createNewVersion(page);
  await tools(page).getByRole("button", { name: "Compare" }).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("region", { name: "Changed", exact: true })).toBeVisible();
  await tools(page).getByRole("button", { name: "Test" }).click();
  await page.getByRole("button", { name: question.failure }).click();
  await pickPart(page, "Shop");
  await expect(page.getByRole("heading", { name: /^If Shop goes down/ })).toBeVisible();
  await page.getByRole("button", { name: "Export", exact: true }).focus();
  await page.keyboard.press("Enter");
  await page.getByRole("button", { name: "Create files" }).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("button", { name: "Download all" })).toBeVisible();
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

test("light is the default on a dark system, and the dark mode switch is kept after a reload", async ({
  page,
}) => {
  await page.emulateMedia({ colorScheme: "dark" });
  await showWebShop(page);
  const html = page.locator("html");
  await expect(html).toHaveAttribute("data-theme", "light");
  await page.getByRole("button", { name: "Archmorph menu" }).click();
  const dark = page.getByRole("switch", { name: "Dark mode" });
  await expect(dark).toHaveAttribute("aria-checked", "false");
  await dark.click();
  await expect(html).toHaveAttribute("data-theme", "dark");
  await expect(dark).toHaveAttribute("aria-checked", "true");
  await page.reload();
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await expect(html).toHaveAttribute("data-theme", "dark");
  await page.getByRole("button", { name: "Web shop on AWS" }).click();
  await page.getByRole("button", { name: "Archmorph menu" }).click();
  await expect(page.getByRole("switch", { name: "Dark mode" })).toHaveAttribute(
    "aria-checked",
    "true",
  );
});

test("on a phone the test sheet lowers and rises by tap, drag and keyboard", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await showWebShop(page);
  await page.getByRole("button", { name: "Test", exact: true }).click();
  const panel = page.getByRole("complementary", { name: "test panel" });
  await expect(panel.getByRole("button", { name: question.failure })).toBeVisible();
  const lower = page.getByRole("button", { name: "Lower the panel" });
  const raise = page.getByRole("button", { name: "Raise the panel" });
  const height = async () => (await panel.boundingBox())?.height ?? 0;
  const bottom = async () => {
    const box = await panel.boundingBox();
    return box ? box.y + box.height : 0;
  };
  await expect(lower).toHaveAttribute("aria-expanded", "true");
  await expect.poll(height).toBeGreaterThan(200);

  await lower.click();
  await expect(raise).toHaveAttribute("aria-expanded", "false");
  await expect.poll(height).toBeLessThanOrEqual(104);
  expect(Math.round(await bottom())).toBe(844);
  await raise.click();
  await expect(lower).toHaveAttribute("aria-expanded", "true");
  // The sheet moves for a moment, so its handle is measured when it stands still.
  let before = 0;
  await expect
    .poll(async () => {
      const last = before;
      before = await height();
      return before > 200 && before === last;
    })
    .toBe(true);

  const handle = await lower.boundingBox();
  if (!handle) throw new Error("The handle has no bounds");
  const x = handle.x + handle.width / 2;
  const y = handle.y + handle.height / 2;
  await page.mouse.move(x, y);
  await page.mouse.down();
  await page.mouse.move(x, y + 60, { steps: 5 });
  await page.mouse.move(x, y + 120, { steps: 5 });
  await page.mouse.up();
  await expect(raise).toHaveAttribute("aria-expanded", "false");
  await expect.poll(height).toBeLessThanOrEqual(104);

  await raise.focus();
  await page.keyboard.press("Enter");
  await expect(lower).toBeFocused();
  await expect(lower).toHaveAttribute("aria-expanded", "true");
  await page.keyboard.press("Space");
  await expect(raise).toBeFocused();
  await expect(raise).toHaveAttribute("aria-expanded", "false");
  await page.keyboard.press("Space");
  await expect(lower).toHaveAttribute("aria-expanded", "true");
  await expect(panel.getByRole("button", { name: question.failure })).toBeVisible();
});

test("on a phone the content of a lowered sheet cannot take the focus", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await showWebShop(page);
  await tools(page).getByRole("button", { name: "Test", exact: true }).click();
  await page.getByRole("button", { name: "Lower the panel" }).click();
  const raise = page.getByRole("button", { name: "Raise the panel" });
  await expect(raise).toHaveAttribute("aria-expanded", "false");
  await raise.focus();
  for (let step = 0; step < 8; step++) {
    await page.keyboard.press("Tab");
    expect(await page.evaluate(() => !!document.activeElement?.closest(".panel-body"))).toBe(false);
  }
});

test("a canvas that cannot load keeps Save and loads when tried again", async ({ page }) => {
  await page.route("**/assets/GraphView-*.js", (route) => route.abort());
  await showWebShop(page);
  await expect(page.getByRole("alert")).toContainText("The picture of your system could not load.");
  await expect(page.getByRole("button", { name: "Save", exact: true })).toBeVisible();
  await page.unroute("**/assets/GraphView-*.js");
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.locator(".react-flow__node")).toHaveCount(6);
});

test("on a phone the canvas ends where a short or moving sheet begins", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await showWebShop(page);
  const canvas = page.locator(".workspace-graph");
  const gap = async (sheet: ReturnType<Page["locator"]>) => {
    const graph = await canvas.boundingBox();
    const top = (await sheet.boundingBox())?.y;
    return graph && top !== undefined ? Math.abs(graph.y + graph.height - top) : Infinity;
  };
  await tools(page).getByRole("button", { name: "Test", exact: true }).click();
  const panel = page.getByRole("complementary", { name: "test panel" });
  await expect.poll(() => gap(panel)).toBeLessThanOrEqual(1);

  await page.getByRole("button", { name: question.failure }).click();
  await expect.poll(() => gap(panel)).toBeLessThanOrEqual(1);

  await page.getByRole("button", { name: "Lower the panel" }).click();
  await expect(panel).toHaveClass(/sheet-lowered/);
  await expect.poll(() => gap(panel)).toBeLessThanOrEqual(1);
  const raise = page.getByRole("button", { name: "Raise the panel" });
  await raise.click();
  await expect(raise).toHaveCount(0);
  await expect.poll(() => gap(panel)).toBeLessThanOrEqual(1);

  const top = async () => (await panel.boundingBox())?.y ?? 0;
  let before = -1;
  await expect
    .poll(async () => {
      const last = before;
      before = await top();
      return before - last;
    })
    .toBe(0);
  const handle = await page.getByRole("button", { name: "Lower the panel" }).boundingBox();
  if (!handle) throw new Error("The handle has no bounds");
  const x = handle.x + handle.width / 2;
  const y = handle.y + handle.height / 2;
  await page.mouse.move(x, y);
  await page.mouse.down();
  await page.mouse.move(x, y + 40, { steps: 5 });
  await expect.poll(top).toBeGreaterThan(before + 30);
  await expect.poll(() => gap(panel)).toBeLessThanOrEqual(1);
  await page.mouse.up();
  await expect(page.getByRole("button", { name: "Lower the panel" })).toBeVisible();

  await page.getByRole("button", { name: "Close panel" }).click();
  await page.locator(".react-flow__node").first().click();
  const details = page.locator(".graph-integrated-panel");
  await expect(details).toBeVisible();
  await expect.poll(() => gap(details)).toBeLessThanOrEqual(1);
});

// 640 pixels is a 1280 pixel window at 200% zoom.
for (const width of [320, 640]) {
  test(`the start page and the workspace do not scroll sideways at ${width} pixels`, async ({
    page,
  }) => {
    const fits = () =>
      page.evaluate(() => {
        const scroller = document.scrollingElement;
        return scroller ? scroller.scrollWidth <= scroller.clientWidth : false;
      });
    await page.setViewportSize({ width, height: 800 });
    await page.goto("/");
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    expect(await fits()).toBe(true);
    await page.getByRole("button", { name: "Web shop on AWS" }).click();
    await expect(tools(page)).toBeVisible();
    await expect(page.locator(".react-flow__node")).toHaveCount(6);
    expect(await fits()).toBe(true);
    await page.getByRole("button", { name: "Test", exact: true }).click();
    await page.getByRole("button", { name: question.failure }).click();
    await pickPart(page, "Orders");
    await expect(page.getByRole("heading", { name: /^If Orders goes down/ })).toBeVisible();
    expect(await fits()).toBe(true);
  });
}

test("with reduced motion the panel opens without moving", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await showWebShop(page);
  await page.getByRole("button", { name: "Test", exact: true }).click();
  const panel = page.getByRole("complementary", { name: "test panel" });
  await expect(panel).toBeVisible();
  await expect(panel).toHaveCSS("animation-name", "none");
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await expect(panel).toHaveCSS("animation-name", "panel-in");
});

test("the web shop graph supports mouse selection, search, and its list", async ({ page }) => {
  await showWebShop(page);
  await page.getByRole("button", { name: "Zoom to fit" }).click();
  await node(page, "aws_ecs_service.shop").click();
  await expect(page.getByRole("heading", { level: 3, name: "shop" })).toBeVisible();
  await expect(page.getByText("Read from your input.")).toBeVisible();
  await expect(page.getByRole("heading", { level: 4, name: "Links", exact: true })).toBeVisible();
  await expect(page.locator(".node-details details")).not.toHaveAttribute("open");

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
  const name = (id?.split(".")[1] ?? "").replaceAll("_", " ");
  await expect(page.getByRole("heading", { level: 3, name, exact: false })).toBeVisible();
});

test("Enter on a part moves the focus into its panel and Escape returns it to the part", async ({
  page,
}) => {
  await showWebShop(page);
  const shop = node(page, "aws_ecs_service.shop");
  await shop.focus();
  await page.keyboard.press("Enter");
  const heading = page.getByRole("heading", { level: 3, name: "Shop" });
  await expect(heading).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(page.locator(".node-details")).toHaveCount(0);
  await expect(shop).toBeFocused();
  await page.waitForTimeout(100);
  expect(
    await page.evaluate(
      () => (document.activeElement as HTMLElement | null)?.getAttribute("data-id") ?? "body",
    ),
  ).toBe("aws_ecs_service.shop");
});

test("in a test, a part is picked by clicking it and a line shows its path", async ({ page }) => {
  await showWebShop(page);
  await tools(page).getByRole("button", { name: "Test" }).click();
  await page.getByRole("button", { name: question.failure }).click();
  await node(page, "aws_sqs_queue.paid_orders").click();
  const panel = page.getByRole("complementary", { name: "test panel" });
  await expect(
    panel.getByRole("heading", { name: "If Paid orders goes down, 3 of 6 parts stop." }),
  ).toBeVisible();
  await expect(page.locator(".node-details")).toHaveCount(0);
  const line = panel.getByRole("button", { name: /^Send receipt/ });
  await expect(line).toContainText("Needs Paid orders");
  await line.click();
  await expect(line).toHaveAttribute("aria-pressed", "true");
  await expect(node(page, "aws_ecs_service.shop").locator(".graph-node")).toHaveClass(
    /impact-dimmed/,
  );
  await expect(
    node(page, "aws_lambda_function.send_receipt").locator(".graph-node"),
  ).not.toHaveClass(/impact-dimmed/);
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
  const readable = `O${name.slice(1).replaceAll("_", " ")}`;
  await expect(part).toHaveAttribute("aria-label", new RegExp(`^${readable}, `));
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
  await expect(page.getByRole("heading", { level: 3, name: readable })).toBeVisible();
  await page.locator(".node-details details summary").click();
  await expect(page.locator(".node-details details")).toContainText(name);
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
  await page.getByRole("button", { name: question.failure }).click();
  await pickPart(page, "Orders");
  await expect(page.getByRole("heading", { name: /^If Orders goes down/ })).toBeVisible();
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
  await expect(page.locator(".node-details")).toContainText("which works with these differences");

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
  await expect(comparison.getByRole("region", { name: "Changed", exact: true })).toBeVisible();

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

test("the list, the part panel and the answers show the same 24 pixel product icon", async ({
  page,
}) => {
  await page.goto("/");
  await page
    .getByRole("textbox")
    .fill('resource "aws_sqs_queue" "orders" {}\nresource "random_id" "suffix" {}');
  await page.getByRole("button", { name: "Show my system" }).click();
  const expectIcon = async (scope: ReturnType<Page["locator"]>) => {
    const icon = scope.locator('img.part-icon[src="/icons/aws/queue.svg"]').first();
    await expect(icon).toHaveAttribute("alt", "");
    await expect(icon.locator("xpath=following-sibling::span[1]")).toHaveText(/^Amazon SQS\b/);
    const box = await icon.boundingBox();
    expect(Math.round(box?.width ?? 0)).toBe(24);
    expect(Math.round(box?.height ?? 0)).toBe(24);
  };

  await openMenuItem(page, "View as a list");
  const list = page.getByRole("list", { name: "Components" });
  await expectIcon(list);
  await expect(list.locator("svg.part-icon")).toHaveCount(1);
  await expect(list.locator("img.part-icon")).toHaveCount(1);

  await node(page, "aws_sqs_queue.orders").click();
  await expectIcon(page.locator(".node-details"));

  await tools(page).getByRole("button", { name: "Test", exact: true }).click();
  await page.getByRole("button", { name: question.failure }).click();
  await pickPart(page, "Orders");
  await expectIcon(page.getByRole("complementary", { name: "test panel" }));
});

for (const { width, height } of [
  { width: 1440, height: 860 },
  { width: 390, height: 844 },
]) {
  test(`after reading a description at ${width} pixels, the first card is below the menu, the dock and the things to check`, async ({
    page,
  }, testInfo) => {
    const evidence = { source: "description", status: "inferred" };
    const part = (id: string, kind: string) => ({
      id,
      name: id,
      kind,
      provider: kind === "unknown" ? "other" : "aws",
      region: null,
      evidence,
    });
    await page.setViewportSize({ width, height });
    await page.route("**/api/capture/description", (route) =>
      route.fulfill({
        json: {
          nodes: [
            part("web", "aws_ecs_service"),
            part("jobs", "aws_sqs_queue"),
            part("orders", "unknown"),
          ],
          connections: [
            { id: "c1", source: "web", target: "jobs", evidence },
            { id: "c2", source: "web", target: "orders", evidence },
          ],
          warnings: ["Check the queue."],
        },
      }),
    );
    await page.goto("/");
    await page.getByRole("textbox", { name: "Terraform" }).fill("A web app that queues jobs");
    await page.getByRole("button", { name: "Show my system" }).click();
    const check = page.getByRole("button", { name: /things? to check$/ });
    await expect(check).toBeVisible();
    const nodes = page.locator(".react-flow__node");
    await expect(nodes).toHaveCount(3);
    const covers = [
      page.getByRole("button", { name: "Archmorph menu" }),
      tools(page),
      check,
      page.locator(".workspace-actions"),
    ];
    await expect(async () => {
      const boxes = await Promise.all((await nodes.all()).map((item) => item.boundingBox()));
      const first = boxes.reduce((top, box) => (box && (!top || box.y < top.y) ? box : top));
      if (!first) throw new Error("A part has no bounds");
      expect(first.x).toBeGreaterThanOrEqual(0);
      expect(first.x + first.width).toBeLessThanOrEqual(width);
      expect(first.y + first.height).toBeLessThanOrEqual(height);
      for (const cover of covers) {
        const box = await cover.boundingBox();
        if (!box) throw new Error("A control has no bounds");
        const apart =
          first.x >= box.x + box.width ||
          box.x >= first.x + first.width ||
          first.y >= box.y + box.height ||
          box.y >= first.y + first.height;
        expect(apart).toBe(true);
      }
    }).toPass();
    await page.screenshot({ path: testInfo.outputPath(`description-${width}.png`) });

    await page.getByRole("button", { name: "Archmorph menu" }).click();
    for (const item of await page.locator(".menu-popover button").all()) {
      const covered = await item.evaluate((element) => {
        const box = element.getBoundingClientRect();
        const top = document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2);
        return !element.contains(top);
      });
      expect(covered, (await item.textContent()) ?? "").toBe(false);
    }
    await page.getByRole("button", { name: "View as a list", exact: true }).click();
    await expect(page.getByRole("list", { name: "Components" })).toBeVisible();
  });
}

test("sixty functions are spread over several columns and fit a desktop window", async ({
  page,
}, testInfo) => {
  await page.setViewportSize({ width: 1440, height: 860 });
  const evidence = { source: "description", status: "inferred" };
  const part = (id: string, kind: string) => ({
    id,
    name: id,
    kind,
    provider: "aws",
    region: null,
    evidence,
  });
  const functions = [...Array(60).keys()].map((index) =>
    part(`orders-fn-${String(index + 1).padStart(2, "0")}`, "aws_lambda_function"),
  );
  const queues = [...Array(7).keys()].map((index) =>
    part(`orders-queue-${index + 1}`, "aws_sqs_queue"),
  );
  await page.route("**/api/capture/description", (route) =>
    route.fulfill({
      json: {
        nodes: [...functions, ...queues],
        connections: functions.map((fn, index) => ({
          id: `c${index}`,
          source: fn.id,
          target: queues[index % 7]?.id,
          evidence,
        })),
        warnings: [],
      },
    }),
  );
  await page.goto("/");
  await page
    .getByRole("textbox", { name: "Terraform" })
    .fill("Sixty functions that each send orders to one of seven queues");
  await page.getByRole("button", { name: "Show my system" }).click();
  const nodes = page.locator(".react-flow__node");
  await expect(nodes).toHaveCount(67);
  await expect(page.locator(".react-flow__edge-routed")).toHaveCount(60);
  await page.getByRole("button", { name: "Zoom to fit" }).click();
  const viewport = page.locator(".react-flow__viewport");
  let transform = "";
  await expect
    .poll(async () => {
      const last = transform;
      transform = (await viewport.getAttribute("style")) ?? "";
      return transform === last;
    })
    .toBe(true);

  const canvas = await page.locator(".react-flow").boundingBox();
  if (!canvas) throw new Error("The canvas has no bounds");
  const overlays = await Promise.all(
    [
      page.getByRole("button", { name: "Archmorph menu" }),
      page.locator(".workspace-actions"),
      tools(page),
      page.locator(".react-flow__controls"),
    ].map(async (overlay) => {
      const box = await overlay.boundingBox();
      if (!box) throw new Error("An overlay has no bounds");
      return box;
    }),
  );
  const boxes = await Promise.all((await nodes.all()).map((node) => node.boundingBox()));
  for (const box of boxes) {
    if (!box) throw new Error("A part has no bounds");
    expect(box.x).toBeGreaterThanOrEqual(canvas.x - 1);
    expect(box.y).toBeGreaterThanOrEqual(canvas.y - 1);
    expect(box.x + box.width).toBeLessThanOrEqual(canvas.x + canvas.width + 1);
    expect(box.y + box.height).toBeLessThanOrEqual(canvas.y + canvas.height + 1);
    for (const overlay of overlays) {
      const overlaps =
        box.x < overlay.x + overlay.width &&
        overlay.x < box.x + box.width &&
        box.y < overlay.y + overlay.height &&
        overlay.y < box.y + box.height;
      expect(overlaps, `A part at ${box.x},${box.y} is under an overlay`).toBe(false);
    }
  }
  const width = boxes[0]?.width ?? 0;
  const columns = new Set(boxes.map((box) => Math.round(box?.x ?? 0))).size;
  const rows = new Set(boxes.map((box) => Math.round(box?.y ?? 0))).size;
  console.log(
    `Sixty functions fit at zoom ${(width / 224).toFixed(2)} in ${rows} rows and ${columns} columns`,
  );
  expect(width).toBeGreaterThanOrEqual(224 * 0.55);
  await expect(page.locator(".graph-canvas-wrap")).not.toHaveClass(/zoom-(very-)?far/);
  expect(columns).toBeGreaterThanOrEqual(4);
  await page.screenshot({ path: testInfo.outputPath("sixty-functions.png") });
});

test("a small graph keeps its usual lines", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 860 });
  await showWebShop(page);
  await expect(page.locator(".react-flow__edge")).not.toHaveCount(0);
  await expect(page.locator(".react-flow__edge-routed")).toHaveCount(0);
});

test("lines are drawn even when the browser never reports the size of a card", async ({ page }) => {
  await page.addInitScript(() => {
    window.ResizeObserver = class {
      observe() {}
      unobserve() {}
      disconnect() {}
    };
  });
  await showWebShop(page);
  await expect(page.locator(".react-flow__edge")).toHaveCount(5);
});

test("Zoom to fit shows every part of a tall system", async ({ page }) => {
  // The browser never reports the size of a card, so fitting cannot work by lucky timing.
  await page.addInitScript(() => {
    const observe = ResizeObserver.prototype.observe;
    ResizeObserver.prototype.observe = function (element, options) {
      if (!element.closest(".react-flow__node")) observe.call(this, element, options);
    };
  });
  await page.goto("/");
  const functions = [...Array(30).keys()].map(
    (i) => `resource "aws_lambda_function" "f${i}" {\n  queue = aws_sqs_queue.q.arn\n}`,
  );
  await page
    .getByRole("textbox")
    .first()
    .fill([...functions, 'resource "aws_sqs_queue" "q" {}'].join("\n"));
  await page.getByRole("button", { name: "Show my system" }).click();
  // The names arrive later and update every card. Fitting has to work after that too.
  await expect(page.locator(".react-flow__node", { hasText: "AWS Lambda" })).toHaveCount(30);
  await page.getByRole("button", { name: "Zoom to fit" }).click();
  await expect
    .poll(() =>
      page.locator(".react-flow__node").evaluateAll((nodes) => {
        const canvas = document.querySelector(".react-flow")?.getBoundingClientRect();
        return nodes.filter((node) => {
          const card = node.getBoundingClientRect();
          return (
            canvas &&
            card.top >= canvas.top &&
            card.bottom <= canvas.bottom &&
            card.left >= canvas.left &&
            card.right <= canvas.right
          );
        }).length;
      }),
    )
    .toBe(31);
});

test("a part read wrongly is corrected, used by tests, saved, undone and redone", async ({
  page,
}) => {
  await showWebShop(page);
  await createNewVersion(page);
  await versions(page).getByRole("button", { name: "Original" }).click();
  const shop = node(page, "aws_ecs_service.shop");
  await shop.focus();
  await page.keyboard.press("Enter");
  await page.getByRole("button", { name: "Correct this" }).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("textbox", { name: "Name" })).toBeFocused();
  await page.getByRole("textbox", { name: "Name" }).fill("Storefront");
  await page.getByLabel("Search products").fill("lambda");
  await page.getByRole("radio", { name: "AWS Lambda" }).focus();
  await page.keyboard.press("Space");
  await expect(page.getByText("Chosen: AWS Lambda")).toBeVisible();
  await page.getByRole("button", { name: "Save correction" }).focus();
  await page.keyboard.press("Enter");

  const panel = page.locator(".node-details");
  await expect(page.getByRole("heading", { level: 3, name: "Storefront" })).toBeFocused();
  await expect(panel).toContainText("Stated by you.");
  await expect(panel).toContainText("Read before as Shop, Amazon ECS");
  await expect(panel).toContainText("aws_ecs_service.shop");
  await expect(panel.locator(".part-product").first()).toContainText("AWS Lambda");
  await expect(page.getByRole("status").filter({ hasText: "Corrected Storefront." })).toHaveText(
    /The new version was removed/,
  );
  await expect(versions(page)).toHaveCount(0);

  await tools(page).getByRole("button", { name: "Test" }).click();
  await page.getByRole("button", { name: question.failure }).click();
  await pickPart(page, "Storefront");
  await expect(page.getByRole("heading", { name: /^If Storefront goes down/ })).toBeVisible();

  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  const saved = JSON.parse((await readFile((await (await download).path()) as string)).toString());
  expect(saved.corrections).toEqual({
    "aws_ecs_service.shop": {
      name: "Storefront",
      kind: "aws_lambda_function",
      provider: "aws",
    },
  });
  const reading = saved.original.nodes.find(
    (part: { id: string }) => part.id === "aws_ecs_service.shop",
  );
  expect(reading).toMatchObject({ name: "shop", kind: "aws_ecs_service" });
  expect(reading.evidence.status).toBe("observed");

  // A correction makes the answer out of date: it is cleared, not shown as current.
  await page.locator("body").click({ position: { x: 5, y: 400 } });
  await page.keyboard.press("Control+z");
  await expect(page.getByRole("heading", { name: /^If Storefront goes down/ })).toHaveCount(0);
  await expect(page.getByRole("status").filter({ hasText: "Correction undone." })).toHaveText(
    /Earlier test answers were cleared/,
  );
  await expect(shop).toContainText(/shop/i);
  await page.keyboard.press("Control+Shift+z");
  await expect(shop).toContainText("Storefront");
  await page.getByRole("button", { name: "Undo", exact: true }).click();
  await expect(shop).not.toContainText("Storefront");
  await page.getByRole("button", { name: "Redo", exact: true }).click();
  await expect(shop).toContainText("Storefront");

  const open = async (design: unknown) =>
    page.getByLabel("Open design").setInputFiles({
      name: "design.json",
      mimeType: "application/json",
      buffer: Buffer.from(JSON.stringify(design)),
    });
  page.on("dialog", (dialog) => dialog.accept());
  const { corrections: _, ...older } = saved;
  await open(older);
  await expect(page.getByText("Design opened.")).toBeVisible();
  await expect(shop).not.toContainText("Storefront");
  await open({
    ...saved,
    corrections: { missing: { name: "X", kind: "unknown", provider: "aws" } },
  });
  await expect(page.getByRole("alert")).toContainText("invalid data");
  await open(saved);
  await expect(shop).toContainText("Storefront");
  await shop.click();
  await page.getByRole("button", { name: "Undo correction" }).click();
  await expect(page.getByRole("heading", { level: 3, name: "Shop" })).toBeFocused();
  await expect(page.locator(".node-details")).toContainText("Read from your input.");
});

test("a part is corrected to something else on a 320 pixel phone", async ({ page }, testInfo) => {
  await page.setViewportSize({ width: 320, height: 800 });
  await showWebShop(page);
  await openMenuItem(page, "View as a list");
  await page.getByRole("button", { name: "Orders", exact: true }).click();
  await page.getByRole("button", { name: "Correct this" }).click();
  await page.getByRole("radio", { name: "Something else" }).check();
  await page.getByRole("textbox", { name: "Name" }).fill("");
  await page.getByRole("button", { name: "Save correction" }).click();
  await expect(page.getByText("Enter a name for this part.")).toBeVisible();
  await expect(page.getByRole("textbox", { name: "Name" })).toBeFocused();
  await page.getByRole("textbox", { name: "Name" }).fill("Ledger");
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(
    true,
  );
  await page.screenshot({ path: testInfo.outputPath("correct-320.png") });
  await page.getByRole("button", { name: "Save correction" }).click();
  await expect(page.locator(".node-details")).toContainText("Read before as Orders");
  await expect(page.getByRole("button", { name: "Undo", exact: true })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(
    true,
  );
  await page.screenshot({ path: testInfo.outputPath("corrected-320.png") });

  // The part is now of an unknown type, so a thing to check sits beside Undo and Redo.
  await page.keyboard.press("Escape");
  const check = page.getByRole("button", { name: "1 thing to check" });
  await expect(check).toBeVisible();
  for (const width of [320, 380, 420, 560, 700]) {
    await page.setViewportSize({ width, height: 800 });
    const menu = await page.getByRole("button", { name: "Archmorph menu" }).boundingBox();
    const first = await check.boundingBox();
    const last = await page.getByRole("button", { name: "Export" }).boundingBox();
    expect(first && menu && first.x >= menu.x + menu.width, `width ${width}`).toBe(true);
    expect(last && last.x + last.width <= width, `width ${width}`).toBe(true);
  }
});

test("the decision report is one file that opens without a connection", async ({
  page,
  context,
}, testInfo) => {
  await showWebShop(page);
  await createNewVersion(page);
  await page.getByRole("button", { name: "Export", exact: true }).click();
  const step = page.getByRole("region", { name: "Decision report" });
  await expect(step).toContainText("what changes in Azure");
  await step.getByLabel("Name of the system").fill("Web shop");
  const download = page.waitForEvent("download");
  await step.getByRole("button", { name: "Download the report" }).click();
  const file = await download;
  expect(file.suggestedFilename()).toBe("decision-report.html");
  await expect(step.getByText("The report was downloaded.")).toBeVisible();
  const path = testInfo.outputPath("decision-report.html");
  await file.saveAs(path);

  await context.setOffline(true);
  const requests: string[] = [];
  const problems: string[] = [];
  const report = await context.newPage();
  report.on("request", (request) => requests.push(request.url()));
  report.on("console", (message) => problems.push(message.text()));
  for (const width of [320, 1200]) {
    await report.setViewportSize({ width, height: 900 });
    await report.goto(`file://${path}`);
    await expect(report.getByRole("heading", { level: 1 })).toHaveText("Web shop");
    await expect(report.getByRole("heading", { level: 2 }).first()).toHaveText("Conclusion");
    expect(await report.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(
      true,
    );
  }
  expect(requests.filter((url) => !url.startsWith("file:"))).toEqual([]);
  expect(problems).toEqual([]);
  await report.getByRole("link", { name: "[1]" }).first().click();
  await expect(report.locator("#s1")).toBeInViewport();
});

test("a link is turned around, removed, restored and refused twice on a 320 pixel phone", async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 800 });
  await showWebShop(page);
  await openMenuItem(page, "View as a list");
  await page.getByRole("button", { name: "Shop", exact: true }).click();
  const links = page.getByRole("list", { name: "Links" });
  const link = links.getByRole("listitem").filter({ hasText: "Shop needs Orders." });
  await expect(link).toContainText("Meaning inferred, not read. Check it.");
  await link.getByRole("button", { name: "Turn around" }).click();
  await expect(page.getByRole("form", { name: "Turn around" })).toContainText(
    "Orders needs Shop. If Shop stops, Orders stops too.",
  );
  await page.getByRole("button", { name: "Save direction" }).click();
  const turned = links.getByRole("listitem").filter({ hasText: "Orders needs Shop." });
  await expect(turned).toContainText("Stated by you. Read before as: Shop needs Orders.");
  await turned.getByRole("button", { name: "Remove" }).click();
  const removed = page.getByRole("list", { name: "Removed links" });
  await expect(removed).toContainText("Orders needs Shop.");
  await removed.getByRole("button", { name: "Restore" }).click();
  await expect(turned).toBeVisible();

  await page.getByRole("button", { name: "Add a link" }).click();
  await page.getByRole("radio", { name: "Shop cannot work without the other part" }).check();
  await page.getByRole("searchbox", { name: "Search parts" }).fill("orders");
  await page.getByRole("radio", { name: "Orders", exact: true }).check();
  await page.getByRole("radio", { name: "From Orders to Shop" }).check();
  await expect(page.getByRole("alert")).toHaveText(
    "Orders is already linked to Shop. Change what that link means instead.",
  );
  await page.getByRole("radio", { name: "From Shop to Orders" }).check();
  await expect(page.getByText("Shop needs Orders. If Orders stops, Shop stops too.")).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(
    true,
  );
  await page.getByRole("button", { name: "Save link" }).click();
  await expect(links.getByRole("listitem").filter({ hasText: "Added by you." })).toContainText(
    "Shop needs Orders.",
  );
  await expect(page.getByRole("heading", { level: 4, name: "Links" })).toBeFocused();
});

test("on a computer a link is drawn from one part to another and then described", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await showWebShop(page);
  const from = node(page, "aws_ecs_service.shop").locator(
    '.react-flow__handle[data-handleid="right-source"]',
  );
  const to = node(page, "aws_lb.front_door");
  await expect(from).toBeVisible();
  const start = await from.boundingBox();
  const end = await to.boundingBox();
  if (!start || !end) throw new Error("The parts have no bounds");
  await page.mouse.move(start.x + start.width / 2, start.y + start.height / 2);
  await page.mouse.down();
  await page.mouse.move(end.x + 4, end.y + end.height / 2, { steps: 10 });
  await page.mouse.up();
  const form = page.locator("form").filter({ hasText: "Add a link" });
  await expect(
    form.getByRole("group", { name: "The other part" }).getByRole("radio", { checked: true }),
  ).toHaveCount(1);
  await expect(form.getByRole("radio").first()).toBeFocused();
});

test("compares a design with newer Terraform files that open it to the internet", async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 800 });
  const group = (cidr: string) => `resource "aws_security_group" "web" {
  ingress {
    from_port = 22
    to_port = 22
    protocol = "tcp"
    cidr_blocks = ["${cidr}"]
  }
}
resource "aws_instance" "app" {
  vpc_security_group_ids = [aws_security_group.web.id]
}
`;
  await page.goto("/");
  await page.getByLabel("Terraform").fill(group("10.0.0.0/8"));
  await page.getByRole("button", { name: "Show my system" }).click();
  await expect(tools(page)).toBeVisible();
  await tools(page).getByRole("button", { name: "Compare" }).click();
  await expect(page.getByRole("radio", { name: "Newer files" })).toBeChecked();
  await expect(page.getByRole("radio", { name: "The new version made here" })).toHaveCount(0);
  await expect(page.getByText(/not read from Terraform/)).toHaveCount(0);

  const newer = page.getByPlaceholder("Paste the newer Terraform");
  await newer.fill(group("0.0.0.0/0"));
  await page.getByRole("button", { name: "Compare newer files" }).click();
  await expect(page.getByRole("heading", { name: "The newer files change 1 part." })).toBeVisible();
  const warning = page.getByText("Firewall: now open to the internet on port 22");
  await expect(warning).toBeVisible();
  await expect(page.locator(".answer-reason").first()).toContainText("Warning:");

  await newer.fill('resource "aws_instance" "app" {');
  await page.getByRole("button", { name: "Compare newer files" }).click();
  await expect(page.locator(".capture-request-error")).toBeVisible();
  await expect(warning).toBeVisible();

  await page
    .getByRole("region", { name: "Changed", exact: true })
    .getByRole("button", { name: /^Web\b/ })
    .click();
  await expect(versions(page).getByRole("button", { name: "Newer files" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  const width = await page.evaluate(() => document.documentElement.scrollWidth);
  expect(width).toBeLessThanOrEqual(320);

  await tools(page).getByRole("button", { name: "Compare" }).click();
  await page.getByRole("button", { name: "Use the newer files from now on" }).click();
  await expect(versions(page)).toHaveCount(0);
  await expect(page.getByText("The newer files are now your design.").first()).toBeAttached();
  await page.getByRole("button", { name: "Undo using the newer files" }).click();
  await expect(warning).toBeVisible();
  await expect(versions(page).getByRole("button", { name: "Original" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
});

for (const width of [1280, 390]) {
  test(`a wish becomes a design that can be changed at ${width} pixels`, async ({ page }) => {
    const part = (id: string, kind: string, area: string) => ({
      id,
      name: id,
      kind,
      provider: kind.startsWith("azurerm_") ? "azure" : "other",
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
    const answer = (chosen: string) => ({
      nodes: [
        {
          ...part("Agents", "archmorph_agent_identity", "Agent platform"),
          provider: "azure",
        },
        part("Gateway", "azurerm_api_management", "Agent platform"),
        part(chosen, "azurerm_virtual_network_gateway", "Network"),
        part("Company tools", "archmorph_on_premises", "Company data centre"),
      ],
      connections: [
        link("Agents", "Gateway"),
        link("Gateway", chosen),
        link(chosen, "Company tools"),
      ],
      warnings: [],
      design: {
        title: "Agent factory",
        summary: "Agents reach company tools through a gateway.",
        assumptions: ["One region."],
        questions: [{ question: "Which link?", options: ["VPN", "ExpressRoute"], chosen }],
      },
    });
    const requests: { text: string; change?: string; current?: { nodes: unknown[] } }[] = [];
    let release: (() => void) | undefined;
    await page.route("**/api/design", async (route) => {
      requests.push(route.request().postDataJSON());
      if (requests.length === 3)
        await new Promise<void>((resolve) => {
          release = resolve;
        });
      await route
        .fulfill({ json: answer(requests.length === 1 ? "VPN" : "ExpressRoute") })
        .catch(() => {});
    });
    page.on("dialog", (dialog) => dialog.accept());
    await page.setViewportSize({ width, height: 800 });
    await page.goto("/");
    await page.getByRole("textbox", { name: "Terraform" }).fill("Create an agent factory on Azure");
    await page.getByRole("button", { name: "Design it", exact: true }).click();
    const card = (name: string) => page.locator(".react-flow__node").filter({ hasText: name });
    await expect(card("Company tools")).toBeVisible();
    const tools = page.getByRole("navigation", { name: "System tools" });
    const about = page.getByRole("heading", { name: "Agent factory" });
    if (width === 390) {
      await expect(about).toBeHidden();
      await tools.getByRole("button", { name: "Design" }).click();
    }
    await expect(about).toBeVisible();
    // The whole picture is shown beside the panel, below the menu.
    if (width === 1280) {
      const panel = await page.locator(".workspace-panel").boundingBox();
      for (const area of await page.locator(".graph-area").all()) {
        await expect(async () => {
          const box = await area.boundingBox();
          expect(box?.x).toBeGreaterThanOrEqual(0);
          expect((box?.x ?? 0) + (box?.width ?? 0)).toBeLessThanOrEqual(panel?.x ?? 0);
        }).toPass();
      }
    }
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(width);

    await page.getByRole("radio", { name: "ExpressRoute" }).check();
    await page.getByRole("button", { name: "Change the design" }).click();
    await expect(card("ExpressRoute")).toHaveCount(1);
    if (width === 1280) await expect(about).toBeFocused();
    expect(requests[1]?.change).toBe("Which link? ExpressRoute");
    expect(requests[1]?.current?.nodes).toHaveLength(4);
    // The panel says what the change did, and the canvas marks it with a word as well.
    if (width === 390) await tools.getByRole("button", { name: "Design" }).click();
    const changes = page.getByRole("region", { name: "What the change did" });
    await expect(changes).toContainText("1 part added, 1 removed.");
    // A removed part is no longer on the canvas, so its details open in the panel.
    const removedVpn = changes.getByText("VPN", { exact: true });
    await expect(removedVpn).toBeVisible();
    await removedVpn.click();
    await expect(changes.getByText("Why VPN is here")).toBeVisible();
    await expect(card("ExpressRoute")).toContainText("Added");
    await expect(page.getByText("Undo: Which link? ExpressRoute")).toBeVisible();
    await changes.getByRole("button", { name: "ExpressRoute" }).click();
    await expect(page.getByRole("heading", { name: "Why it was added" })).toBeVisible();
    await tools.getByRole("button", { name: "Design" }).click();
    await page.getByRole("button", { name: "Go back to the design before" }).click();
    await expect(card("VPN")).toHaveCount(1);
    await expect(card("VPN")).not.toContainText("Added");
    await expect(changes).toHaveCount(0);

    // A late answer never replaces what the person did in the meantime.
    if (width === 390) return;
    await page.getByLabel("What should be different?").fill("Use ExpressRoute");
    await page.getByRole("button", { name: "Change the design" }).click();
    await expect.poll(() => release).toBeTruthy();
    await card("Agents").click();
    await page.getByRole("button", { name: "Correct this" }).click();
    await page.getByRole("textbox", { name: "Name" }).fill("Front desk");
    await page.getByRole("button", { name: "Save correction" }).click();
    release?.();
    await expect(card("Front desk")).toHaveCount(1);
    await expect(page.locator(".part-product").first()).toContainText("Azure");
    await expect(card("VPN")).toHaveCount(1);
    await tools.getByRole("button", { name: "Design" }).click();
    await expect(page.getByRole("button", { name: "Change the design" })).toBeVisible();

    // The proposal belongs to the original design, so it is not edited beside another version.
    await createNewVersion(page);
    await tools.getByRole("button", { name: "Design" }).click();
    await expect(about).toBeHidden();
    await page.getByRole("button", { name: "Show the original" }).click();
    await expect(about).toBeVisible();
  });
}
