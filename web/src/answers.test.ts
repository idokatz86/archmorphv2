import { expect, test } from "vitest";
import {
  changeSummary,
  compromiseSummary,
  failureSummary,
  movedTo,
  readableName,
  trafficSummary,
} from "./answers";
import type { GraphData } from "./GraphView";

const read = { source: "main.tf:1", status: "observed" as const };
const part = (id: string, name: string, region: string | null = "eu") => ({
  id,
  name,
  kind: `aws_${id}`,
  provider: "aws" as const,
  region,
  evidence: read,
});
const graph: GraphData = {
  nodes: [
    part("front", "front_door"),
    part("shop", "shop"),
    part("orders", "orders"),
    part("receipts", "receipts"),
    part("mail", "mail", null),
    part("paid", "paid_orders"),
  ],
  connections: [
    { id: "c1", source: "front", target: "shop", evidence: read },
    { id: "c2", source: "shop", target: "orders", evidence: read },
    { id: "c3", source: "shop", target: "receipts", evidence: read },
  ],
};

test("names are written as on the canvas", () => {
  expect(readableName("front_door")).toBe("Front door");
});

test("failure: several parts stop, with reasons in order of distance", () => {
  const summary = failureSummary(
    graph,
    { type: "node", value: "orders" },
    {
      affected: [
        { node_id: "front", status: "failed", path: ["orders", "shop", "front"] },
        { node_id: "orders", status: "failed", path: ["orders"] },
        { node_id: "shop", status: "failed", path: ["orders", "shop"] },
      ],
      unknown: [],
      total: 6,
      affected_count: 3,
      unaffected_count: 3,
    },
  );
  expect(summary.sentence).toBe("If Orders goes down, 3 of 6 parts stop.");
  expect(summary.bar).toEqual(["stops", "stops", "stops", "fine", "fine", "fine"]);
  expect(summary.groups[0]?.lines.map((line) => [line.name, line.reason, line.tag])).toEqual([
    ["Orders", "You switched this off", "off"],
    ["Shop", "Needs Orders", "stops"],
    ["Front door", "Needs Shop, which needs Orders", "stops"],
  ]);
  expect(summary.limits[0]).toContain("Backups, copies and retries");
});

test("failure: one part stops", () => {
  const summary = failureSummary(
    graph,
    { type: "node", value: "paid" },
    {
      affected: [{ node_id: "paid", status: "failed", path: ["paid"] }],
      unknown: [],
      total: 6,
      affected_count: 1,
      unaffected_count: 5,
    },
  );
  expect(summary.sentence).toBe("If Paid orders goes down, 1 of 6 parts stops.");
});

test("failure: weakened and unknown-location parts are separate and named as such", () => {
  const summary = failureSummary(
    graph,
    { type: "region", value: "eu" },
    {
      affected: [
        { node_id: "orders", status: "failed", path: ["orders"] },
        { node_id: "receipts", status: "degraded", path: ["receipts"] },
      ],
      unknown: ["mail"],
      total: 6,
      affected_count: 2,
      unaffected_count: 3,
    },
  );
  expect(summary.sentence).toBe(
    "If region eu goes down, 1 of 6 parts stops, and 1 is weakened. 1 more part has an unknown location, so it might stop too.",
  );
  expect(summary.groups.map((group) => group.title)).toEqual([
    "Stops",
    "Weakened",
    "Unknown location",
  ]);
  expect(summary.groups[2]?.lines[0]?.reason).toBe(
    "Its region is not recorded, so it might stop too",
  );
  expect(summary.bar).toEqual(["stops", "weakened", "unknown", "fine", "fine", "fine"]);
});

test("failure: a weakened part with an unknown location says it might stop", () => {
  const summary = failureSummary(
    graph,
    { type: "zone", value: "a" },
    {
      affected: [{ node_id: "mail", status: "degraded", path: ["orders", "mail"] }],
      unknown: ["mail"],
      total: 6,
      affected_count: 1,
      unaffected_count: 5,
    },
  );
  expect(summary.groups.map((group) => group.title)).toEqual(["Weakened"]);
  expect(summary.groups[0]?.lines[0]?.notes).toEqual([
    "Its zones are not recorded, so it might stop too",
  ]);
});

test("failure: none affected", () => {
  const summary = failureSummary(
    graph,
    { type: "zone", value: "a" },
    { affected: [], unknown: [], total: 6, affected_count: 0, unaffected_count: 6 },
  );
  expect(summary.sentence).toBe("If zone a goes down, no part stops.");
  expect(summary.groups).toEqual([]);
});

const limits = ["Reach follows requests and needs, not placement such as a subnet or a network."];
const reach = (node_id: string, path: string[], sensitivity: string) => ({
  node_id,
  path,
  steps: path.length - 1,
  sensitivity,
  crosses_tool_gateway: false,
  crosses_approval_step: false,
});

test("attack: counts parts in reach and puts sensitive parts first", () => {
  const summary = compromiseSummary(graph, "front", {
    possible: [],
    reachable: [
      reach("front", ["front"], "not_sensitive"),
      reach("shop", ["front", "shop"], "not_sensitive"),
      reach("orders", ["front", "shop", "orders"], "sensitive"),
      reach("receipts", ["front", "shop", "receipts"], "unknown"),
    ],
    limits,
  });
  expect(summary.sentence).toBe(
    "If Front door is taken over, an attacker could reach 3 other parts, and 1 of them holds something sensitive. 1 is of unknown type, so it might too.",
  );
  expect(summary.groups.map((group) => group.title)).toEqual([
    "Taken over",
    "Holds something sensitive",
    "Unknown type",
    "Nothing sensitive found",
  ]);
  const orders = summary.groups[1]?.lines[0];
  expect(orders?.reason).toBe("Reached from Front door through Shop");
  expect(orders?.notes).not.toContain("Holds something sensitive");
  expect(summary.groups[2]?.lines[0]?.tag).toBe("unknownType");
  expect(summary.limits).toEqual(limits);
});

test("attack: one part and none in reach", () => {
  const one = compromiseSummary(graph, "shop", {
    possible: [],
    reachable: [
      reach("shop", ["shop"], "not_sensitive"),
      reach("orders", ["shop", "orders"], "sensitive"),
    ],
    limits,
  });
  expect(one.sentence).toBe(
    "If Shop is taken over, an attacker could reach 1 other part, and 1 of them holds something sensitive.",
  );
  expect(one.groups[1]?.lines[0]?.reason).toBe("Reached directly from Shop");
  const none = compromiseSummary(graph, "orders", {
    possible: [],
    reachable: [reach("orders", ["orders"], "sensitive")],
    limits,
  });
  expect(none.sentence).toBe("If Orders is taken over, an attacker could reach no other part.");
});

test("attack: parts behind a link of unknown meaning are listed under We cannot tell", () => {
  const summary = compromiseSummary(graph, "shop", {
    possible: ["receipts", "mail"],
    reachable: [reach("shop", ["shop"], "not_sensitive")],
    limits,
  });
  expect(summary.sentence).toBe(
    "If Shop is taken over, an attacker could reach no other part. We cannot tell for 2 more parts.",
  );
  const group = summary.groups.at(-1);
  expect(group?.title).toBe("We cannot tell");
  expect(group?.lines.map((line) => [line.name, line.tag, line.reason])).toEqual([
    [
      "Mail",
      "cannotTell",
      "The design does not say why it is linked, so an attacker might reach it too",
    ],
    [
      "Receipts",
      "cannotTell",
      "The design does not say why it is linked, so an attacker might reach it too",
    ],
  ]);
});

const effect = (node_id: string, path: string[], status: string, receivers = [] as string[]) => ({
  node_id,
  path,
  status,
  note: `Note for ${node_id}.`,
  scaling_mode: "fixed",
  buffer_warning: null,
  possible_receivers: receivers.map((id) => ({ node_id: id, depends_on: node_id })),
});

test("traffic: names the first likely bottleneck and groups the rest", () => {
  const summary = trafficSummary(graph, "front", {
    multiplier: 5,
    possible: [],
    assumption: "The multiplier is passed on unchanged.",
    affected: [
      effect("orders", ["front", "shop", "orders"], "likely_bottleneck"),
      effect("front", ["front"], "check_limits", ["paid"]),
      effect("shop", ["front", "shop"], "needs_configuration"),
      effect("receipts", ["front", "shop", "receipts"], "unknown"),
    ],
  });
  expect(summary.sentence).toBe(
    "If traffic to Front door grows 5 times, Orders is the first likely bottleneck. 1 part is of unknown type and was not checked.",
  );
  expect(summary.groups.map((group) => group.title)).toEqual([
    "Will not keep up",
    "Needs a setting",
    "Should cope within its limits",
    "Unknown",
  ]);
  expect(summary.groups[0]?.lines[0]?.reason).toBe(
    "Gets traffic from Shop, which gets it from Front door",
  );
  expect(summary.groups[0]?.lines[0]?.notes).toEqual(["Note for orders."]);
  expect(summary.receivers).toEqual([
    { id: "paid", name: "Paid orders", reason: "Needs Front door", notes: [] },
  ]);
  expect(summary.limits).toEqual(["The multiplier is passed on unchanged."]);
});

test("traffic: one part, settings only, and nothing affected", () => {
  const one = trafficSummary(graph, "paid", {
    multiplier: 2,
    possible: [],
    assumption: "a",
    affected: [effect("paid", ["paid"], "needs_configuration")],
  });
  expect(one.sentence).toBe(
    "If traffic to Paid orders grows 2 times, no part is a likely bottleneck, but 1 needs a setting to keep up.",
  );
  const fine = trafficSummary(graph, "paid", {
    multiplier: 10,
    possible: [],
    assumption: "a",
    affected: [effect("paid", ["paid"], "check_limits")],
  });
  expect(fine.sentence).toBe(
    "If traffic to Paid orders grows 10 times, 1 part should cope within its limits.",
  );
  const quiet = trafficSummary(graph, "paid", {
    multiplier: 10,
    possible: [],
    assumption: "a",
    affected: [effect("paid", ["paid"], "not_affected")],
  });
  expect(quiet.sentence).toBe(
    "If traffic to Paid orders grows 10 times, no part it reaches needs to scale.",
  );
  expect(quiet.groups[0]?.title).toBe("Not affected by traffic");
  expect(quiet.groups[0]?.lines[0]?.tag).toBeUndefined();
  const unknown = trafficSummary(graph, "mail", {
    multiplier: 2,
    possible: [],
    assumption: "a",
    affected: [effect("mail", ["mail"], "unknown")],
  });
  expect(unknown.sentence).toBe(
    "If traffic to Mail grows 2 times, no known part is a bottleneck. 1 part is of unknown type and was not checked.",
  );
});

test("change: says how many parts move and lists no match first", () => {
  const moved = {
    ...graph,
    nodes: graph.nodes.map((node) =>
      node.id === "mail" ? node : { ...node, provider: "azure" as const },
    ),
  };
  const entry = (node_id: string, verdict: string, differences: string[] = []) => ({
    node_id,
    original_kind: "a",
    new_kind: "b",
    verdict,
    differences,
    location_required: verdict !== "unsupported",
  });
  const summary = changeSummary(
    {
      graph: moved,
      report: {
        entries: [
          entry("front", "equivalent"),
          entry("shop", "works_with_changes", ["Scaling differs."]),
          entry("orders", "equivalent"),
          entry("receipts", "equivalent"),
          entry("mail", "unsupported"),
          entry("paid", "equivalent"),
        ],
      },
    },
    "gcp",
  );
  expect(summary.sentence).toBe("5 of 6 parts move to Azure. 1 has no match.");
  expect(summary.groups.map((group) => group.title)).toEqual([
    "No match",
    "Needs changes",
    "Stays the same",
  ]);
  expect(summary.groups[1]?.lines[0]?.notes).toEqual(["Scaling differs."]);
});

test("change: counts only parts that move, in the cloud the version was made for", () => {
  const entry = (node_id: string, verdict: string) => ({
    node_id,
    original_kind: "a",
    new_kind: "b",
    verdict,
    differences: [],
    location_required: false,
  });
  const summary = changeSummary(
    {
      graph,
      cloud: "gcp",
      report: {
        entries: [
          entry("front", "equivalent"),
          entry("shop", "unchanged"),
          entry("orders", "unchanged"),
          entry("mail", "unsupported"),
        ],
      },
    },
    "azure",
  );
  expect(summary.sentence).toBe(
    "1 of 4 parts move to Google Cloud. 1 has no match. 2 are already there.",
  );
});

test("change: explains each part added for AI agents in one sentence", () => {
  const summary = changeSummary(
    {
      graph: {
        nodes: [
          {
            ...part("agent_runtime", "Agent runtime"),
            evidence: { source: "Run agents in a dedicated runtime.", status: "proposed" },
          },
        ],
        connections: [],
      },
      added: [{ node_id: "agent_runtime" }],
      covered: [
        { part: "code", name: "Isolated code", node_id: "agent_runtime", reason: "In a sandbox." },
        { part: "memory", name: "Memory", node_id: "agent_runtime", reason: "In Sessions." },
      ],
    },
    "azure",
  );
  expect(summary.sentence).toBe("1 part is added to make it ready for AI agents.");
  expect(summary.groups[0]?.lines[0]?.reason).toBe("Run agents in a dedicated runtime.");
  expect(summary.groups[0]?.lines[0]?.notes).toEqual([]);
  expect(summary.groups[1]?.title).toBe("Covered without a new part");
  expect(summary.groups[1]?.lines.map((line) => [line.key, line.name])).toEqual([
    ["code", "Isolated code"],
    ["memory", "Memory"],
  ]);
  expect(summary.groups[1]?.lines[0]?.reason).toBe("Done by Agent runtime. In a sandbox.");
});

test("change: a part matched from the catalog says it was inferred", () => {
  const summary = changeSummary(
    {
      graph: {
        ...graph,
        nodes: graph.nodes.map((node) =>
          node.id === "shop"
            ? { ...node, provider: "azure" as const, evidence: { ...read, status: "inferred" } }
            : node,
        ),
      },
      cloud: "azure",
      report: {
        entries: [
          {
            node_id: "shop",
            original_kind: "a",
            new_kind: "b",
            verdict: "works_with_changes",
            differences: ["Scaling differs."],
            location_required: true,
          },
        ],
      },
    },
    "azure",
  );
  expect(summary.groups[0]?.lines[0]?.notes).toEqual([
    "Scaling differs.",
    "Inferred, not read. Check it.",
  ]);
});

test("change: does not claim what changed when the reply has no details", () => {
  expect(changeSummary({ graph }, "azure").sentence).toBe(
    "The new version has 6 parts. No details about the change were returned.",
  );
});

test("change: a moved part names the settings to set again", () => {
  const entry = (node_id: string, verdict: string, settings_to_set?: string[]) => ({
    node_id,
    original_kind: "a",
    new_kind: "b",
    verdict,
    differences: [],
    location_required: false,
    settings_to_set,
  });
  const summary = changeSummary(
    {
      graph,
      cloud: "azure",
      report: {
        entries: [
          entry("front", "equivalent", ["inbound_rule", "public_access", "copies"]),
          entry("shop", "equivalent"),
          entry("mail", "unsupported", ["encryption"]),
        ],
      },
    },
    "aws",
  );
  const lines = summary.groups.flatMap((group) => group.lines);
  expect(lines.find((line) => line.id === "front")?.notes).toEqual([
    "Set again in Azure: firewall rules, public access, number of copies",
  ]);
  expect(lines.find((line) => line.id === "shop")?.notes).toEqual([]);
  expect(lines.find((line) => line.id === "mail")?.notes).toEqual([]);
});

test("failure: parts that cannot be reached are counted and listed on their own", () => {
  const summary = failureSummary(
    graph,
    { type: "node", value: "front" },
    {
      affected: [
        { node_id: "front", status: "failed", path: ["front"] },
        { node_id: "shop", status: "unreachable", path: ["front", "shop"] },
      ],
      unknown: [],
      total: 6,
      affected_count: 2,
      unaffected_count: 4,
    },
  );
  expect(summary.sentence).toBe(
    "If Front door goes down, 1 of 6 parts stops and 1 cannot be reached.",
  );
  expect(summary.bar).toEqual(["stops", "unreachable", "fine", "fine", "fine", "fine"]);
  expect(summary.groups.map((group) => group.title)).toEqual(["Stops", "Cannot be reached"]);
  expect(summary.groups[1]?.lines.map((line) => [line.name, line.reason, line.tag])).toEqual([
    ["Shop", "Reached through Front door", "unreachable"],
  ]);
});

test("failure: a part that cannot be reached with an unknown location says it might stop", () => {
  const summary = failureSummary(
    graph,
    { type: "zone", value: "a" },
    {
      affected: [
        { node_id: "front", status: "failed", path: ["front"] },
        { node_id: "shop", status: "unreachable", path: ["front", "shop"] },
      ],
      unknown: ["shop"],
      total: 6,
      affected_count: 2,
      unaffected_count: 4,
    },
  );
  expect(summary.groups.map((group) => group.title)).toEqual(["Stops", "Cannot be reached"]);
  expect(summary.groups[1]?.lines[0]?.notes).toEqual([
    "Its zones are not recorded, so it might stop too",
  ]);
});

test("failure: a link that nobody can explain is not blamed on the location", () => {
  const evidence = { source: "main.tf:1", status: "observed" as const };
  const part = (id: string) => ({
    id,
    name: id,
    kind: "aws_s3_bucket",
    provider: "aws" as const,
    region: "eu-west-1",
    evidence,
  });
  const link = {
    id: "link",
    source: "archive",
    target: "suffix",
    kind: "unknown" as const,
    evidence,
  };
  const design = { nodes: [part("suffix"), part("archive")], connections: [link] };
  const data = {
    affected: [{ node_id: "suffix", status: "failed" as const, path: ["suffix"] }],
    unknown: ["archive"],
    total: 2,
    affected_count: 1,
    unaffected_count: 0,
  };
  const summary = failureSummary(design, { type: "node", value: "suffix" }, data);
  expect(summary.sentence).toBe(
    "If Suffix goes down, 1 of 2 parts stops. We cannot tell for 1 more part.",
  );
  expect(summary.groups.map((group) => group.title)).toEqual(["Stops", "We cannot tell"]);
  expect(summary.groups[1]?.lines[0]?.reason).toBe(
    "The design does not say why it is linked, so it might stop too",
  );

  // A region such as "EU" is recorded, but does not say which region that is.
  const unlinked = failureSummary(
    { ...design, connections: [] },
    { type: "region", value: "eu-west-1" },
    data,
  );
  expect(unlinked.groups[1]?.lines[0]?.reason).toBe(
    "The design does not tell us enough, so it might stop too",
  );
});

test("traffic: parts behind a link of unknown meaning are listed under We cannot tell", () => {
  const summary = trafficSummary(graph, "paid", {
    multiplier: 2,
    possible: ["mail"],
    assumption: "a",
    affected: [effect("paid", ["paid"], "check_limits")],
  });
  expect(summary.sentence).toBe(
    "If traffic to Paid orders grows 2 times, 1 part should cope within its limits. We cannot tell for 1 more part.",
  );
  expect(summary.groups.map((group) => group.title)).toEqual([
    "Should cope within its limits",
    "We cannot tell",
  ]);
  expect(summary.groups[1]?.lines[0]).toMatchObject({
    name: "Mail",
    tag: "cannotTell",
    reason: "The design does not say why it is linked, so it might get this traffic too",
  });
});

test("an answer that rests on a worked-out kind says so, and a link without kind does not", () => {
  const data = {
    affected: [
      { node_id: "orders", status: "failed" as const, path: ["orders"] },
      { node_id: "shop", status: "failed" as const, path: ["orders", "shop"] },
    ],
    unknown: [],
    total: 6,
    affected_count: 2,
    unaffected_count: 4,
  };
  const notes = (design: GraphData) =>
    failureSummary(design, { type: "node", value: "orders" }, data).groups[0]?.lines.map((line) => [
      line.name,
      line.notes,
    ]);
  const worked = {
    ...graph,
    connections: graph.connections.map((link) =>
      link.id === "c2"
        ? { ...link, kind: "needs" as const, kind_status: "inferred" as const }
        : link,
    ),
  };
  expect(notes(worked)).toEqual([
    ["Orders", []],
    ["Shop", ["We worked this out from a reference in the file."]],
  ]);
  expect(notes(graph)).toEqual([
    ["Orders", []],
    ["Shop", []],
  ]);
  const read = {
    ...graph,
    connections: graph.connections.map((link) =>
      link.id === "c2"
        ? { ...link, kind: "needs" as const, kind_status: "observed" as const }
        : link,
    ),
  };
  expect(notes(read)?.[1]).toEqual(["Shop", []]);
});

test("traffic: a possible receiver whose need was worked out says so", () => {
  const data = {
    multiplier: 2,
    possible: [],
    assumption: "a",
    affected: [effect("front", ["front"], "check_limits", ["paid"])],
  };
  const link = (kind_status: "inferred" | "observed") => ({
    ...graph,
    connections: [
      ...graph.connections,
      {
        id: "c4",
        source: "paid",
        target: "front",
        evidence: read,
        kind: "needs" as const,
        kind_status,
      },
    ],
  });
  expect(trafficSummary(link("inferred"), "front", data).receivers[0]?.notes).toEqual([
    "We worked this out from a reference in the file.",
  ]);
  expect(trafficSummary(link("observed"), "front", data).receivers[0]?.notes).toEqual([]);
  expect(trafficSummary(graph, "front", data).receivers[0]?.notes).toEqual([]);
});

test("the note about a reference is only for the link that the answer used", () => {
  const link = (
    source: string,
    target: string,
    kind: "needs" | "sends_to",
    from = "main.tf:1",
  ) => ({
    id: `${source}-${target}`,
    source,
    target,
    kind,
    kind_status: kind === "needs" ? ("inferred" as const) : ("observed" as const),
    evidence: { source: from, status: "observed" as const },
  });
  const attack = (connections: GraphData["connections"]) =>
    compromiseSummary({ ...graph, connections }, "front", {
      possible: [],
      reachable: [
        reach("front", ["front"], "not_sensitive"),
        reach("shop", ["front", "shop"], "not_sensitive"),
      ],
      limits,
    }).groups.flatMap((group) => group.lines.flatMap((line) => line.notes));
  const note = "We worked this out from a reference in the file.";
  expect(attack([link("front", "shop", "needs")])).toEqual([note]);
  expect(attack([link("front", "shop", "sends_to"), link("shop", "front", "needs")])).toEqual([]);
  expect(attack([link("front", "shop", "needs", "shop.png: HTTPS:443")])).toEqual([]);

  const growth = trafficSummary(
    {
      ...graph,
      connections: [
        link("front", "shop", "needs"),
        { ...link("paid", "shop", "needs"), kind_status: "observed" as const },
      ],
    },
    "front",
    {
      multiplier: 2,
      possible: [],
      assumption: "a",
      affected: [
        effect("front", ["front"], "check_limits"),
        effect("shop", ["front", "shop"], "check_limits", ["paid"]),
      ],
    },
  );
  expect(growth.receivers[0]?.notes).toEqual([note]);
});

test("change: a piece of another part needs no decision of its own", () => {
  const entry = (node_id: string, goes_with: string | null) => ({
    node_id,
    original_kind: "a",
    new_kind: "a",
    verdict: "unsupported",
    differences: [],
    location_required: false,
    goes_with,
  });
  const note = "Goes with the load balancer. Set it up again there.";
  const summary = changeSummary(
    { graph, cloud: "azure", report: { entries: [entry("front", note), entry("mail", null)] } },
    "aws",
  );
  expect(summary.sentence).toBe(
    "0 of 2 parts move to Azure. 1 has no match. 1 goes with another part.",
  );
  expect(summary.groups.map((group) => [group.title, group.lines.map((line) => line.id)])).toEqual([
    ["No match", ["mail"]],
    ["Goes with another part", ["front"]],
  ]);
  expect(summary.groups[1]?.lines[0]?.reason).toBe(note);
});

test("the cloud of a move comes from the move, not from the picker", () => {
  const nodes = graph.nodes.map((node) => ({ ...node, provider: "azure" as const }));
  const entry = {
    node_id: "front",
    original_kind: "a",
    new_kind: "b",
    verdict: "works_with_changes",
    differences: [],
    location_required: true,
  };
  const old = { graph: { ...graph, nodes }, report: { entries: [entry] } };
  expect(movedTo(old, "gcp")).toBe("azure");
  expect(movedTo({ ...old, cloud: "aws" }, "gcp")).toBe("aws");
  expect(movedTo({ graph, report: { entries: [] } }, "gcp")).toBe("gcp");
});
