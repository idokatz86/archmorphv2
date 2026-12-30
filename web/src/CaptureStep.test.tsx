import { expect, test } from "vitest";
import { detectKind } from "./CaptureStep";

test.each([
  ["unquoted resource labels", "resource aws_a example {}"],
  ["an unquoted provider label", "provider aws { }"],
  ["mixed labels", 'resource aws_s3_bucket "logs" {\n}'],
  ["a data block", "data aws_ami ubuntu {\n}"],
  ["an ephemeral block", 'ephemeral "random_password" "db" {}'],
  ["a module", 'module network {\n  source = "./network"\n}'],
  ["a variable", "variable region {}"],
  ["an output", 'output "url" {\n  value = 1\n}'],
  ["moved", "moved {\n  from = aws_a.old\n  to = aws_a.new\n}"],
  ["import", 'import {\n  to = aws_a.example\n  id = "x"\n}'],
  ["removed", "removed {\n  from = aws_a.old\n}"],
  ["check", "check health {\n}"],
  ["only locals", "locals {}"],
  ["only terraform", 'terraform {\n  required_version = ">= 1.5"\n}'],
  ["comments first", '# Shop\n// Owner: team\n/* Draft\n   only */\nresource "aws_lb" "front" {}'],
  ["Windows line endings", "# Shop\r\n\r\nresource aws_lb front {\r\n}\r\n"],
  ["a byte order mark", "\uFEFFprovider aws {}"],
  ["indentation", "  \tresource aws_lb front {}"],
])("reads %s as Terraform", (_name, value) => {
  expect(detectKind(value, "description")).toBe("terraform");
});

test.each([
  ["plain words", "A web shop with a database and a queue"],
  ["block words in a sentence", "The provider is AWS and each resource has a module owner."],
  ["a block type inside a comment", "# resource aws_a example {}"],
])("reads %s as a description", (_name, value) => {
  expect(detectKind(value, "terraform")).toBe("description");
});

test("keeps the fallback for empty input", () => {
  expect(detectKind(" \r\n", "diagram")).toBe("diagram");
});

test("reads many blank lines quickly", () => {
  const start = performance.now();
  expect(detectKind(`${"\n".repeat(200_000)}A web shop`, "terraform")).toBe("description");
  expect(performance.now() - start).toBeLessThan(500);
});

test.each([
  "Create for me an agent factory on Azure with connectivity to the on-prem",
  "I want an agent platform on AWS",
  "Can you design a web shop?",
  "תבנה לי מערכת להזמנת תורים",
])("reads a wish as something to design: %s", (value) => {
  expect(detectKind(value, "description")).toBe("design");
});

test.each([
  "A web shop with a database",
  "Users create orders in the web app",
  "The design team uses a file share",
])("keeps a description of a system: %s", (value) => {
  expect(detectKind(value, "description")).toBe("description");
});
