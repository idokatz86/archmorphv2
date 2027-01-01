import { fireEvent, render, screen } from "@testing-library/react";
import { expect, test } from "vitest";
import type { GraphData } from "./graph";
import { pictureArea, pictureLimit, pictureName, pictureSize, xmlSafe } from "./picture";
import { PictureStep } from "./StudioSteps";

test("a picture is sharp on a slide, smaller for a small system and never too large", () => {
  expect(pictureSize(1500, 900)).toEqual({ width: 3000, height: 1800, scale: 2, reduced: false });
  expect(pictureSize(800, 400).width).toBe(2400);
  // A small system is not blown up beyond four times.
  expect(pictureSize(300, 200)).toEqual({ width: 1200, height: 800, scale: 4, reduced: false });
  const wide = pictureSize(12_000, 900);
  expect(wide.reduced).toBe(true);
  expect(wide.width).toBe(pictureLimit);
  const tall = pictureSize(1400, 20_000);
  expect(tall.reduced).toBe(true);
  expect(Math.max(tall.width, tall.height)).toBeLessThanOrEqual(pictureLimit);
  // Within the side limit, but more pixels than Safari on a phone can draw.
  const square = pictureSize(2500, 2500);
  expect(square.reduced).toBe(true);
  expect(square.width * square.height).toBeLessThanOrEqual(pictureArea);
});

test("characters that XML forbids do not stop the picture", () => {
  expect(xmlSafe("Web\u0001shop\uD800 🇮🇱\tמערכת")).toBe("Web\uFFFDshop\uFFFD 🇮🇱\tמערכת");
});

const graph: GraphData = {
  nodes: [
    {
      id: "shop",
      name: "Shop",
      kind: "service",
      provider: "aws",
      region: null,
      evidence: { source: "main.tf:1", status: "observed" },
    },
  ],
  connections: [],
};

test("the file is named after the system, in any script", () => {
  expect(pictureName("מערכת הזמנות")).toBe("מערכת הזמנות.png");
  expect(pictureName("  Web shop: v2 / EU  ")).toBe("Web shop v2 EU.png");
  expect(pictureName("..\\secret\u202e")).toBe("secret.png");
  expect(pictureName("")).toBe("system.png");
  // A long name is cut between whole characters, not inside an emoji.
  const long = pictureName(`${"a".repeat(99)}🇮🇱 more`);
  expect(long).toBe(`${"a".repeat(99)}🇮🇱.png`);
  expect(long.isWellFormed()).toBe(true);
});

test("when the picture cannot be made, the person is told what to do", async () => {
  render(<PictureStep graph={graph} name="Shop" open />);
  fireEvent.click(screen.getByRole("button", { name: "Download the picture" }));
  expect((await screen.findByRole("alert")).textContent).toBe(
    "The system is not shown yet. Nothing in your design was changed. Try again, or try another browser on a computer.",
  );
  expect(screen.getByRole("button", { name: "Download the picture" })).toHaveProperty(
    "disabled",
    false,
  );
});

test("a picture that waits for the icons stops when what is shown changes", async () => {
  // The catalog with the icons is still loading.
  document.body.innerHTML =
    '<div class="graph-view"><div class="graph-canvas"></div><p class="catalog-status" data-loading=""></p></div>';
  const view = render(<PictureStep graph={graph} name="Shop" open />);
  fireEvent.click(screen.getByRole("button", { name: "Download the picture" }));
  expect(screen.getByRole("status").textContent).toBe("Making the picture…");
  view.rerender(<PictureStep graph={graph} name="Shop" open={false} />);
  expect(
    await screen.findByText(
      "The picture was stopped because what is shown changed. Nothing was downloaded; open Export and try again.",
    ),
  ).toBeTruthy();
  expect(screen.queryByRole("alert")).toBeNull();
});
