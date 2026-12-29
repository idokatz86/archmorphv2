import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";
import { Sources } from "./StudioSteps";

afterEach(cleanup);

test("names the publisher of each source, with a number when there are several", () => {
  render(
    <Sources
      urls={[
        "https://docs.aws.amazon.com/a.html",
        "https://learn.microsoft.com/c",
        "https://aws.amazon.com/b",
        "https://notmicrosoft.com/d",
      ]}
    />,
  );
  fireEvent.click(screen.getByText("Sources (4)"));
  expect(screen.getAllByRole("link").map((link) => link.firstChild?.textContent)).toEqual([
    "AWS 1",
    "AWS 2",
    "Microsoft",
    "notmicrosoft.com",
  ]);
  expect(screen.getByRole("link", { name: /^Microsoft documentation/ })).toHaveProperty(
    "href",
    "https://learn.microsoft.com/c",
  );
});
