from unittest import TestCase

from solver import agrees, solve


def failure(nodes, links, target, loss, cloud="aws"):
    case = {"cloud": cloud, "nodes": nodes, "links": links}
    return solve(case, {"kind": "keeps_working", "target": target, "failure": loss})


class SurvivalTests(TestCase):
    def test_cutoff_uses_shortest_whole_way(self):
        parts = {part: {} for part in ("app", "mid", "sender", "helper", "lost")}
        links = [
            ["lost", "sends_to", "mid"],
            ["mid", "sends_to", "app"],
            ["sender", "sends_to", "app"],
            ["sender", "needs", "helper"],
            ["helper", "needs", "lost"],
        ]
        self.assertEqual(
            failure(parts, links, "app", {"type": "node", "value": "lost"}),
            [{"status": "broken", "paths": [["app", "mid", "lost"]]}],
        )

    def test_stopped_target_uses_causes_not_cutoff(self):
        parts = {part: {} for part in ("app", "dep", "lost")}
        links = [["lost", "sends_to", "app"], ["app", "needs", "dep"], ["dep", "needs", "lost"]]
        self.assertEqual(
            failure(parts, links, "app", {"type": "node", "value": "lost"}),
            [{"status": "broken", "paths": [["app", "dep", "lost"]]}],
        )

    def test_cutoff_does_not_stop_dependents(self):
        parts = {part: {} for part in ("app", "dep", "lost")}
        links = [["lost", "sends_to", "dep"], ["app", "needs", "dep"]]
        self.assertEqual(
            failure(parts, links, "app", {"type": "node", "value": "lost"}),
            [{"status": "holds"}],
        )

    def test_loop_loses_reachability_when_its_only_ingress_stops(self):
        parts = {part: {} for part in ("lost", "relay", "app")}
        links = [
            ["lost", "sends_to", "relay"],
            ["relay", "sends_to", "app"],
            ["app", "sends_to", "relay"],
        ]
        self.assertEqual(
            failure(parts, links, "app", {"type": "node", "value": "lost"}),
            [{"status": "broken", "paths": [["app", "relay", "lost"]]}],
        )

    def test_unknown_receiver_or_same_type_placement_can_save(self):
        parts = {part: {} for part in ("app", "other", "lost")}
        for kind in ("sends_to", "placed_in"):
            with self.subTest(kind=kind):
                links = [["app", kind, "lost"], ["app", "unknown", "other"]]
                self.assertEqual(
                    failure(parts, links, "app", {"type": "node", "value": "lost"}),
                    [{"status": "cannot_tell", "missing": [["app", "other"]]}],
                )

    def test_unknown_live_sender_can_save(self):
        parts = {part: {} for part in ("app", "other", "lost")}
        links = [["lost", "sends_to", "app"], ["other", "unknown", "app"]]
        self.assertEqual(
            failure(parts, links, "app", {"type": "node", "value": "lost"}),
            [{"status": "cannot_tell", "missing": [["other", "app"]]}],
        )

    def test_all_and_only_pivotal_placements_are_missing(self):
        parts = {
            "app": {"zones": ["us-east-1a", "us-east-1b"]},
            "a": {},
            "b": {},
            "secondary": {},
            "unrelated": {},
        }
        links = [["app", "needs", "a"], ["app", "needs", "b"], ["a", "unknown", "secondary"]]
        # The unknown link can add a dependency, so its meaning can matter too.
        self.assertEqual(
            failure(parts, links, "app", {"type": "zone", "value": "us-east-1a"}),
            [
                {
                    "status": "cannot_tell",
                    "missing": [
                        ["a", "secondary"],
                        ["a", "zone"],
                        ["b", "zone"],
                        ["secondary", "zone"],
                    ],
                }
            ],
        )

    def test_already_stopped_target_masks_uncertain_dependency(self):
        parts = {part: {} for part in ("app", "other")}
        links = [["app", "unknown", "other"]]
        self.assertEqual(
            failure(parts, links, "app", {"type": "node", "value": "app"}),
            [{"status": "broken", "paths": [["app"]]}],
        )

    def test_azure_any_zone_loses_regional_pair_not_number(self):
        parts = {
            "app": {"zones": ["1", "2"]},
            "local": {"zones": ["1"]},
            "remote": {"zones": ["1"], "region": "northeurope"},
        }
        links = [["app", "sends_to", "local"], ["app", "sends_to", "remote"]]
        self.assertEqual(
            failure(parts, links, "app", {"type": "any_zone"}, "azure"), [{"status": "holds"}]
        )

    def test_bare_azure_zone_rejects_two_zoned_regions(self):
        parts = {"a": {"zones": ["1"]}, "b": {"zones": ["1"], "region": "northeurope"}}
        with self.assertRaises(ValueError):
            failure(parts, [], "a", {"type": "zone", "value": "1"}, "azure")

    def test_azure_any_zone_witness_identifies_region_when_needed(self):
        for other_region in ("northeurope", None):
            with self.subTest(other_region=other_region):
                parts = {
                    "app": {"zones": ["1"]},
                    "other": {"zones": ["1"], "region": other_region},
                }
                self.assertEqual(
                    failure(parts, [], "app", {"type": "any_zone"}, "azure"),
                    [
                        {
                            "status": "broken",
                            "paths": [["app"]],
                            "failure": {"type": "zone", "value": "1", "region": "westeurope"},
                        }
                    ],
                )

    def test_azure_missing_region_matters_even_with_zone_number_recorded(self):
        parts = {"app": {"zones": ["1", "2"]}, "dep": {"zones": ["1"], "region": None}}
        loss = {"type": "zone", "value": "1", "region": "westeurope"}
        self.assertEqual(
            failure(parts, [["app", "needs", "dep"]], "app", loss, "azure"),
            [{"status": "cannot_tell", "missing": [["dep", "region"]]}],
        )

    def test_any_zone_does_not_force_loss_from_an_incomplete_location(self):
        for cloud, zones, dep, missing in (
            ("aws", ["us-east-1a", "us-east-1b"], {}, "zone"),
            ("azure", ["1", "2"], {"zones": ["1"], "region": None}, "region"),
        ):
            with self.subTest(cloud=cloud):
                parts = {"app": {"zones": zones}, "dep": dep}
                self.assertEqual(
                    failure(parts, [["app", "needs", "dep"]], "app", {"type": "any_zone"}, cloud),
                    [{"status": "cannot_tell", "missing": [["dep", missing]]}],
                )

    def test_any_zone_can_break_only_if_unknown_receivers_share_a_zone(self):
        parts = {"app": {"zones": ["us-east-1a", "us-east-1b"]}, "a": {}, "b": {}}
        links = [["app", "sends_to", "a"], ["app", "sends_to", "b"]]
        self.assertEqual(
            failure(parts, links, "app", {"type": "any_zone"}),
            [{"status": "cannot_tell", "missing": [["a", "zone"], ["b", "zone"]]}],
        )

    def test_aws_and_gcp_zone_names_hold_their_region(self):
        for cloud, here, away in (
            ("aws", ["us-east-1a", "us-east-1b"], "us-west-2"),
            ("gcp", ["us-central1-a", "us-central1-b"], "europe-west1"),
        ):
            home = here[0].removesuffix("a").removesuffix("-")
            links = [["app", "needs", "dep"]]
            lost = {"type": "zone", "value": here[0]}
            for region, status in ((away, "holds"), (home, "cannot_tell")):
                with self.subTest(cloud=cloud, region=region):
                    parts = {"app": {"zones": here}, "dep": {"region": region}}
                    self.assertEqual(failure(parts, links, "app", lost, cloud)[0]["status"], status)
            with self.subTest(cloud=cloud, case="the region is written as a zone"):
                parts = {"app": {"region": here[0]}}
                for lost in ({"type": "region", "value": home}, {"type": "zone", "value": here[0]}):
                    self.assertEqual(failure(parts, [], "app", lost, cloud)[0]["status"], "broken")
            with self.subTest(cloud=cloud, case="only the zones are written"):
                parts = {"app": {"region": None, "zones": here}}
                for region, status in ((home, "broken"), (away, "holds")):
                    lost = {"type": "region", "value": region}
                    self.assertEqual(failure(parts, [], "app", lost, cloud)[0]["status"], status)


class ReachTests(TestCase):
    def test_missing_includes_non_shortest_routes_and_routes_to_either_goal(self):
        case = {
            "cloud": "aws",
            "nodes": {part: {} for part in ("actor", "data", "exit", "detour", "dead")},
            "links": [
                ["actor", "needs", "data"],
                ["actor", "needs", "detour"],
                ["actor", "unknown", "exit"],
                ["detour", "unknown", "data"],
                ["detour", "unknown", "exit"],
                ["detour", "unknown", "dead"],
            ],
        }
        promise = {"kind": "never_carries_out", "source": "actor", "data": "data", "exit": "exit"}
        expected = {
            "status": "cannot_tell",
            "missing": [["actor", "exit"], ["detour", "data"], ["detour", "exit"]],
        }
        self.assertEqual(solve(case, promise), [expected])

    def test_grader_requires_nonempty_subset_of_missing_facts(self):
        expected = {"status": "cannot_tell", "missing": [["a", "b"], ["a", "c"]]}
        for missing, right in (([["a", "b"]], True), ([], False), ([["b", "a"]], False)):
            with self.subTest(missing=missing):
                self.assertEqual(
                    agrees(expected, {"status": "cannot_tell", "missing": missing}, {}), right
                )
