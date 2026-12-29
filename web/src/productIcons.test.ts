import { readFileSync } from "node:fs";
import { expect, test } from "vitest";
import { capabilityMap, type GraphNode, productOf, type Setting } from "./graph";

const catalog = JSON.parse(readFileSync("../server/src/archmorph/catalog.json", "utf8")) as {
  capabilities: { name: string; services: Record<string, unknown> }[];
  products: { cloud: string; icon: string }[];
};

const icons = new Set([
  ...catalog.capabilities.flatMap(({ name, services }) =>
    Object.keys(services).map((cloud) => `${cloud}/${name}`),
  ),
  ...catalog.products.map(({ cloud, icon }) => `${cloud}/${icon}`),
]);

test.each([...icons])("%s has a product icon that only draws", (icon) => {
  const svg = readFileSync(`public/icons/${icon}.svg`, "utf8");
  expect(svg).toContain("<svg");
  expect(svg).not.toMatch(/<script|<foreignObject|\son\w+=|href="(?!#)/i);
});

const map = capabilityMap(catalog);
const database = (kind: string, settings: Record<string, string>): GraphNode => ({
  id: "db",
  name: "db",
  kind,
  provider: kind.startsWith("google_") ? "gcp" : "aws",
  region: null,
  settings: Object.entries(settings).map(
    ([name, value]) => ({ name, value, source: "main.tf:1" }) as Setting,
  ),
  evidence: { source: "main.tf:1", status: "observed" },
});

test.each([
  ["aws_db_instance", { engine: "mysql" }, "Amazon RDS for MySQL"],
  ["aws_db_instance", { engine: "oracle-ee" }, "Amazon RDS for Oracle"],
  ["aws_rds_cluster", { engine: "aurora-mysql" }, "Amazon Aurora MySQL"],
  ["google_sql_database_instance", { engine_version: "MYSQL_8_0" }, "Cloud SQL for MySQL"],
  ["google_sql_database_instance", { engine: "mysql" }, "Cloud SQL for MySQL"],
  ["aws_db_instance", { engine_version: "8.0" }, "Amazon RDS for PostgreSQL"],
  ["aws_db_instance", { engine: "something-new" }, "Amazon RDS (something-new)"],
])("%s with %o is called %s", (kind, settings, name) => {
  expect(productOf(map, database(kind, settings))?.serviceName).toBe(name);
});

test("a database is named by its engine in the other cloud too", () => {
  const part = database("aws_rds_cluster", { engine: "aurora-mysql" });
  expect(productOf(map, part, "google_sql_database_instance")?.serviceName).toBe(
    "Cloud SQL for MySQL",
  );
});
