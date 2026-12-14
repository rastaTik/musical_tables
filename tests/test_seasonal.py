from copy import deepcopy
import json
from datetime import date, timedelta
from unittest.mock import patch

import database
from board_catalog import read_catalog
from business import Rejected, la_today
from operations import create_booking, lookup, verify_payment_date
from seasonal import CampaignValidation, campaign_status, draft_campaign, localized, storefront, validate_campaign
from server import public_storefront
from seasonal_compact import build_offer
from test_core import DatabaseCase, test_order


class SeasonalFixture:
    def setUp(self):
        super().setUp()
        self.today = la_today()
        self.item = draft_campaign()
        self.day = next(self.today + timedelta(days=n) for n in range(1, 8) if
                        (self.today + timedelta(days=n)).weekday() not in (0, 1))
        self.item.update(id="new-year", state="published", title=localized("Նոր տարի", "New Year", "Новый год"),
                         description=localized("Տոներ", "Holiday dishes", "Праздничные блюда"), image="table.jpg",
                         display_start=(self.today - timedelta(days=1)).isoformat(), display_end=self.day.isoformat(),
                         order_start=self.today.isoformat(), order_end=self.today.isoformat(), fulfillment=[self.day.isoformat()])
        with database.transaction() as db:
            product = read_catalog(db)["products"][0]
        self.item["products"] = [{**product, "id": "kufta", "limit": 3}]
        self.store()

    def store(self):
        with database.transaction(write=True) as db:
            validate_campaign(db, self.item)
            db.execute("INSERT INTO seasonal_campaigns VALUES (?,?) ON CONFLICT(id) DO UPDATE "
                       "SET configuration=excluded.configuration", (self.item["id"], json.dumps(self.item)))

    def request(self, *items, **kwargs):
        return test_order(date=self.day.isoformat(), items=list(items), **kwargs)


class SeasonalTests(SeasonalFixture, DatabaseCase):
    def test_compact_offer_reuses_cents_and_preserves_existing_advanced_values(self):
        payload = dict(title=self.item["title"], description=self.item["description"], image="boards-editorial.jpg",
                       price="150.00", priority=1, start=self.today.isoformat(), end=self.day.isoformat(),
                       promote=True, fulfillment=[self.day.isoformat()])
        item = build_offer(payload, None, True)
        item.update(id="compact-test", state="published")
        item["hero"].update(focal=[25, 70], mobile="fruit.jpg")
        item["order_end"] = self.today.isoformat()
        item["products"][0]["summary"] = localized("Ամփոփում", "Custom summary", "Краткое описание")
        with database.transaction() as db:
            validate_campaign(db, item)
            updated = build_offer({**payload, "price": "155.25"}, item, True)
            validate_campaign(db, updated)
        self.assertEqual(updated["products"][0]["variants"][0]["price"], 15525)
        self.assertEqual(updated["products"][0]["photos"], ["boards-editorial.jpg"])
        self.assertEqual(updated["products"][0]["summary"], item["products"][0]["summary"])
        self.assertEqual(updated["hero"], item["hero"])
        self.assertEqual(updated["order_end"], item["order_end"])
    def test_incomplete_translations_and_unpriced_products_can_save_only_as_draft(self):
        self.item.update(state="draft", title=localized(en="Draft"), display_end="")
        self.item["products"][0]["name"] = localized()
        self.item["products"][0]["variants"][0]["price"] = 0
        self.store()
        self.assertEqual(self.item["products"][0]["variants"][0]["price"], 0)
        self.item["state"] = "published"
        with database.transaction() as db, self.assertRaises(CampaignValidation) as error:
            validate_campaign(db, self.item)
        self.assertEqual(error.exception.field, "story")

    def test_homepage_places_only_eligible_offers_once(self):
        with database.transaction() as db:
            self.assertEqual(public_storefront(db)["homepage_campaigns"], {"hero": "new-year", "featured": []})
        second = deepcopy(self.item)
        second.update(id="winter-menu", priority=1)
        hidden = deepcopy(second)
        hidden.update(id="hidden-promo", promote=False)
        with database.transaction(write=True) as db:
            for item in (second, hidden):
                validate_campaign(db, item)
                db.execute("INSERT INTO seasonal_campaigns VALUES (?,?)", (item["id"], json.dumps(item)))
        with database.transaction() as db:
            self.assertEqual(public_storefront(db)["homepage_campaigns"], {"hero": "new-year", "featured": ["winter-menu"]})
        with database.transaction(write=True) as db:
            db.execute("INSERT INTO date_overrides VALUES (?,?)", (self.day.isoformat(), 0))
        with database.transaction() as db:
            self.assertEqual(public_storefront(db)["homepage_campaigns"], {"hero": None, "featured": []})

    def test_shared_store_promotion_and_date_states(self):
        with database.transaction() as db:
            self.assertEqual(storefront(db, self.today)["campaigns"][0]["id"], "new-year")
            self.assertEqual(storefront(db, self.today - timedelta(days=1))["campaigns"][0]["status"], "coming")
            self.assertEqual(storefront(db, self.today - timedelta(days=2))["campaigns"], [])
            self.assertEqual(storefront(db, self.day + timedelta(days=1))["campaigns"], [])
        self.item["enabled"] = False
        self.store()
        with database.transaction() as db:
            self.assertEqual(storefront(db, self.today)["campaigns"], [])

    def test_mixed_cart_prices_and_capacity(self):
        order = create_booking(self.request({"sku": "new-year~kufta", "variant": "small", "quantity": 2, "unit": 1},
                                            {"sku": "fruit", "variant": "medium", "quantity": 1}))
        self.assertEqual(order["total"], 20000)
        self.assertEqual(order["deposit"], 2000)
        record = lookup(order["token"])
        self.assertEqual(json.loads(record["snapshot"])["items"][0]["campaign"], "new-year")
        with database.transaction() as db:
            verify_payment_date(db, record)
        with database.transaction(write=True) as db:
            db.execute("INSERT INTO date_overrides VALUES (?,?)", (self.day.isoformat(), 0))
        with database.transaction() as db, self.assertRaisesRegex(Rejected, "capacity"):
            verify_payment_date(db, record)
        with self.assertRaisesRegex(Rejected, "capacity"):
            create_booking(self.request({"sku": "new-year~kufta", "variant": "small", "quantity": 1}))

    def test_order_window_and_variant_quantity_limit(self):
        with self.assertRaisesRegex(Rejected, "items"):
            create_booking(self.request({"sku": "new-year~kufta", "variant": "small", "quantity": 2},
                                        {"sku": "new-year~kufta", "variant": "large", "quantity": 2}))
        with self.assertRaisesRegex(Rejected, "date_conflict"):
            create_booking(test_order(date=(self.day + timedelta(days=1)).isoformat(),
                                      items=[{"sku": "new-year~kufta", "variant": "small", "quantity": 1}]))
        with patch("operations.la_today", return_value=self.today + timedelta(days=1)):
            with self.assertRaisesRegex(Rejected, "campaign_closed"):
                create_booking(self.request({"sku": "new-year~kufta", "variant": "small", "quantity": 1}))
