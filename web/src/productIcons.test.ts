import { readFileSync } from "node:fs";
import { expect, test } from "vitest";

const catalog = JSON.parse(readFileSync("../server/src/archmorph/catalog.json", "utf8")) as {
  capabilities: { name: string; services: Record<string, unknown> }[];
};

test.each(
  catalog.capabilities.flatMap(({ name, services }) =>
    Object.keys(services).map((cloud) => `${cloud}/${name}`),
  ),
)("%s has a product icon that only draws", (icon) => {
  const svg = readFileSync(`public/icons/${icon}.svg`, "utf8");
  expect(svg).toContain("<svg");
  expect(svg).not.toMatch(/<script|<foreignObject|\son\w+=|href="(?!#)/i);
});
