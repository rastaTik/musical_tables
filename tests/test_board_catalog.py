import json
import unittest

import database
from board_catalog import public_catalog, read_catalog, validate_catalog
from business import Rejected
from operations import create_booking, lookup, now, settle
from test_core import DatabaseCase, test_order


class BoardCatalogTests(DatabaseCase):
    def store(self, config):
        validate_catalog(config)
        with database.transaction(write=True) as db:
            db.execute("INSERT INTO board_catalog VALUES (1, ?) ON CONFLICT(id) DO UPDATE "
                       "SET configuration = excluded.configuration", (json.dumps(config),))

    def catalog(self):
        with database.transaction() as db:
            return read_catalog(db)

    def test_multi_variant_price_is_server_owned_and_snapshot_is_stable(self):
        config = self.catalog()
        config["delivery_fee"] = 500
        config["tax_bps"] = 750
        config["products"][0]["variants"][0]["price"] = 7000
        self.store(config)
        booking = create_booking(test_order(order=None, payment="cash", expected_total=18275, items=[
            {"sku": "cheese", "variant": "small", "quantity": 1, "unit": 1},
            {"sku": "cheese", "variant": "medium", "quantity": 1, "unit": 1},
        ]))
        self.assertEqual(booking["total"], 18275)
        self.assertEqual(booking["deposit"], 5483)
        config["products"][0]["variants"][0]["price"] = 1
        self.store(config)
        order = lookup(booking["token"])
        snapshot = json.loads(order["snapshot"])
        self.assertEqual(snapshot["totals"], {"subtotal": 16500, "fee": 500, "tax": 1275, "total": 18275})
        self.assertEqual([(line["variant"], line["unit"]) for line in snapshot["items"]], [("small", 7000), ("medium", 9500)])
        self.assertFalse(settle(order["id"], "failed", 1, "usd", now()))
        self.assertEqual(lookup(booking["token"])["status"], "held")
        self.assertTrue(settle(order["id"], "deposit", 5483, "usd", now()))
        self.assertEqual(lookup(booking["token"])["status"], "awaiting_confirmation")

    def test_rejects_stale_quotes_invalid_variants_and_duplicate_lines(self):
        line = {"sku": "cheese", "variant": "small", "quantity": 1}
        for items in ([], [line, line], [{**line, "quantity": 101}], [{**line, "variant": "unknown"}]):
            with self.subTest(items=items), self.assertRaisesRegex(Rejected, "items"):
                create_booking(test_order(items=items))
        with self.assertRaisesRegex(Rejected, "price_changed"):
            create_booking(test_order(items=[line], expected_total=1))

    def test_admin_catalog_visibility_availability_and_validation(self):
        config = self.catalog()
        config["products"][0]["visible"] = False
        config["products"][1]["variants"][0]["available"] = False
        self.store(config)
        with database.transaction() as db:
            catalog = public_catalog(db)
        self.assertNotIn("cheese", [product["id"] for product in catalog["products"]])
        self.assertFalse(catalog["products"][0]["variants"][0]["available"])
        for sku in ("cheese", "fruit"):
            with self.subTest(sku=sku), self.assertRaisesRegex(Rejected, "items"):
                create_booking(test_order(items=[{"sku": sku, "variant": "small", "quantity": 1}]))
        config["products"][0]["photos"] = ["../outside.jpg"]
        with self.assertRaisesRegex(Rejected, "Invalid catalog"):
            self.store(config)


if __name__ == "__main__":
    unittest.main()
