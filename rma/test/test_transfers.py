"""Project transfers, static routes and manual draft lifecycle."""

import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tsukuru.catalog import registry, tool
from tsukuru.design import layer_review
from tsukuru.editing import cmd, page
from tsukuru.player import position_matches
from tsukuru.project import Project
from tsukuru.review import goal_met, receipt
from tsukuru.routes import Grid, route
from tsukuru.transfers import landing, review_transfers


def door(mid, x=3, y=3):
    return cmd(201, 0, mid, x, y, 6, 1)


class TransferTest(unittest.TestCase):
    def setUp(self):
        self.p = Project()
        self.pg = self.p.event(1, 2)["pages"][0]

    def test_demo_and_edit(self):
        r = tool(self.p, "review_transfers", {})
        self.assertEqual(r["counts"], {"missing_map": 1, "no_path": 1})
        self.assertFalse(receipt("review_transfers", {}, r, self.p)["passed"])
        src = r["rows"][0]
        self.assertEqual(src["target"], [9, 1, 1])
        a = {k: src[k] for k in ("mapId", "eventId", "page", "line")}
        self.assertEqual(list(a.values()), [1, 2, 1, 1])
        self.pg["list"][0] = door(9)
        self.p.stage("revise_event", dict(**a, type="transfer", toMap=2, toX=8, toY=8))
        command = self.p.event(1, 2)["pages"][0]["list"][0]
        self.assertEqual(command, door(2, 8, 8))
        r = review_transfers(self.p)
        self.assertEqual(r["counts"], {"clear": 1, "no_return": 1})
        self.assertTrue(receipt("review_transfers", {}, r, self.p)["passed"])

    def test_nested_common_cycles_and_unlinked_doors(self):
        self.p.common = [
            None,
            dict(id=1, name="A", list=[cmd(117, 2)]),
            dict(id=2, name="B", list=[cmd(117, 1), door(2)]),
            dict(id=3, name="C", list=[door(1, 8, 8)]),
        ]
        self.pg["list"] = [cmd(117, 1), cmd(117, 2)]
        r = review_transfers(self.p)
        self.assertEqual(r["counts"], {"clear": 2, "no_return": 1})
        self.assertEqual(r["rows"][1]["commonId"], 2)
        self.assertEqual(r["rows"][1]["line"], 2)
        self.p.map(2)["events"].append(copy.deepcopy(self.p.event(1, 1)))
        self.p.event(2, 1)["pages"][0]["list"] = [cmd(117, 3)]
        self.assertEqual(review_transfers(self.p)["counts"], {"clear": 2})

    def test_all_pages_and_variable_transfer(self):
        self.pg["list"] = [cmd(201, 1, 2, 3, 4)]
        self.p.event(1, 2)["pages"].append(
            page(
                {},
                [cmd(108, "locked"), door(2, -1)],
                dict(switch1Valid=True, switch1Id=3),
            )
        )
        report = review_transfers(self.p)
        self.assertEqual(report["rows"][0]["page"], 2)
        self.assertEqual(report["rows"][0]["line"], 2)
        self.assertEqual(report["rows"][1]["variableIds"], [2, 3, 4])
        self.assertEqual(
            report["counts"], {"variable": 1, "out_of_bounds": 1, "no_path": 1}
        )
        self.assertFalse(goal_met(self.p, dict(kind="valid_transfers", mapId=1)))

    def test_invalid_parameters_do_not_crash_or_connect(self):
        self.pg["list"] = [cmd(201), cmd(201, False, 2, 1, 1), cmd(201, 2, 2, 1, 1)]
        self.pg["list"].append(door(1, 8, 8))
        self.assertEqual(
            review_transfers(self.p)["counts"],
            {"malformed": 3, "no_path": 1, "clear": 1},
        )
        self.assertFalse(goal_met(self.p, dict(kind="valid_transfers", mapId=1)))
        self.p.start[0] = 42
        self.assertIn("missing_start", review_transfers(self.p)["counts"])

    def test_static_landing_reasons(self):
        g = Grid(self.p, 1, sparse=True)
        for xy, code in [
            ((0, 0), "blocked"),
            ((7, 7), "occupied"),
            ((18, 12), "touch_transfer"),
            ((23, 1), "out_of_bounds"),
            ((8, 8), "clear"),
        ]:
            self.assertEqual(landing(g, *xy), code)
        self.p.tiles = []
        self.assertEqual(landing(Grid(self.p, 1, sparse=True), 8, 8), "unknown_tile")

    def test_sparse_grid_matches_full_review(self):
        for version in ("XP", "VXAce", "MV", "MZ"):
            self.p.version = version
            self.p.legacy = version in ("XP", "VXAce")
            self.assertIn("review_transfers", registry(self.p))
            m = self.p.design(1)
            g = Grid(self.p, 1, sparse=True)
            masks = list(g.mask)
            self.assertEqual(masks, Grid(self.p, 1).mask)
            metrics = layer_review(m, {})
            self.assertEqual(masks.count(15), metrics["blocked"])
            self.assertEqual(masks.count(None), metrics["unknown"])

    def test_isolated_tile_and_horizontal_loop(self):
        g = Grid(self.p, 2)
        x, y = 0, 4
        g.mask = [15] * g.size
        g.mask[g.index((x, y))] = 0
        g.mask[g.index((g.w - 1, y))] = 0
        self.assertEqual(landing(g, x, y), "no_exit")
        g.m["scrollType"] = 2
        self.assertEqual(landing(g, x, y), "clear")
        g.mask[g.index((g.w - 1, y))] = 4
        self.assertEqual(landing(g, x, y), "no_exit")

    def test_transfer_is_not_an_npc_standing_tile(self):
        xy = (18, 12)
        for verb in ("front", "walk", "counter"):
            self.assertFalse(
                route(self.p, self.p.start, 1, {xy: (2, verb)})["complete"]
            )
        self.assertTrue(route(self.p, self.p.start, 1, {xy: (2, "touch")})["complete"])

    def test_excluded_landing_is_not_a_detour(self):
        self.pg["list"] = [door(2)]
        target = {(4, 3): (2, "walk")}
        self.assertTrue(route(self.p, self.p.start, 2, target)["complete"])
        self.assertFalse(
            route(self.p, self.p.start, 2, target, avoid=[(2, 3, 3)])["complete"]
        )

    def test_pagination_keeps_error_totals(self):
        self.pg["list"] = [door(2) for _ in range(48)] + [door(99)]
        page_one = review_transfers(self.p)
        page_two = review_transfers(self.p, page_one["next"])
        self.assertEqual(page_one["rows"][0]["line"], 49)
        self.assertEqual(page_one["next"], 40)
        self.assertIsNone(page_two["next"])
        self.assertEqual(page_two["errors"], 1)
        self.assertEqual(
            page_one["rows"] + page_two["rows"],
            review_transfers(self.p, full=True)["rows"],
        )

    def test_position_receipt(self):
        s = dict(mapId=1, x=0, y=3)
        self.assertTrue(position_matches(s, [1, 0, 3]))
        for target in ([1, 0, 4], [2, 0, 3], [True, 0, 3], [1, False, 3], [1, 0], None):
            self.assertFalse(position_matches(s, target))
