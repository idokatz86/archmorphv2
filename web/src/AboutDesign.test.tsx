import { fireEvent, render, screen } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import { AboutDesign, isProposal, type Proposal } from "./AboutDesign";

const proposal: Proposal = {
  text: "Create an agent factory",
  notes: {
    title: "Agent factory",
    summary: "Agents reach company tools through a gateway.",
    assumptions: ["One region."],
    questions: [
      { question: "Which link?", options: ["VPN", "ExpressRoute"], chosen: "VPN" },
      { question: "Which access?", options: ["Read only", "Write"], chosen: "Read only" },
    ],
  },
};

test("sends only the answers that changed, with what the person wrote", () => {
  const onChange = vi.fn();
  render(
    <AboutDesign
      proposal={proposal}
      onChange={onChange}
      onCancel={() => {}}
      request={{ loading: false, message: "" }}
    />,
  );
  const send = screen.getByRole("button", { name: "Change the design" });
  expect(send).toHaveProperty("disabled", true);
  fireEvent.click(screen.getByRole("radio", { name: "ExpressRoute" }));
  fireEvent.change(screen.getByRole("textbox"), { target: { value: "Add a second site" } });
  fireEvent.click(send);
  expect(onChange).toHaveBeenCalledWith("Which link? ExpressRoute\nAdd a second site");
});

test("a saved proposal must have the right shape", () => {
  expect(isProposal(proposal)).toBe(true);
  expect(isProposal({ ...proposal, notes: { ...proposal.notes, questions: [{}] } })).toBe(false);
  expect(isProposal({ ...proposal, notes: { ...proposal.notes, title: 4 } })).toBe(false);
});
