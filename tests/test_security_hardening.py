from io import BytesIO
from unittest.mock import Mock, patch

from PIL import Image, PngImagePlugin

import admin_auth
from business import Rejected
import portal_access
from seasonal_admin import normalize_media
from server import Handler
from test_core import DatabaseCase


class SecurityHardeningTests(DatabaseCase):
    def test_upload_is_decoded_resized_and_metadata_is_removed(self):
        original = BytesIO()
        metadata = PngImagePlugin.PngInfo()
        metadata.add_text("Description", "sample metadata")
        Image.new("RGBA", (2500, 4), (220, 82, 31, 127)).save(original, "PNG", pnginfo=metadata)
        data = original.getvalue()
        clean = normalize_media(data, "image/png")
        with Image.open(BytesIO(clean)) as image:
            image.load()
            self.assertEqual(image.size[0], 2400)
            self.assertEqual(image.mode, "RGBA")
            self.assertEqual(image.getpixel((0, 0))[3], 127)
            self.assertNotIn("Description", image.info)
        for body, media in ((data, "image/jpeg"), (data[:33], "image/png"), (b"", "image/png")):
            with self.assertRaises(Rejected):
                normalize_media(body, media)

    def test_booking_limit_and_portal_limit_are_independent(self):
        with patch.object(portal_access, "_hits", portal_access.OrderedDict()), patch.object(portal_access, "monotonic", return_value=1) as clock:
            self.assertTrue(all(portal_access.allowed("127.0.0.9", "booking") for _ in range(20)))
            self.assertFalse(portal_access.allowed("127.0.0.9", "booking"))
            self.assertTrue(portal_access.allowed("127.0.0.9"))
            clock.return_value = 61
            self.assertTrue(portal_access.allowed("127.0.0.9", "booking"))

    def test_password_reset_and_replacement_link_response_are_private(self):
        for path in ("/admin/reset-password", "/admin/orders/" + "a" * 24 + "/portal"):
            handler = Mock(path_only=path)
            Handler.respond(handler, 200)
            headers = dict(call.args for call in handler.send_header.call_args_list)
            self.assertEqual(headers["Referrer-Policy"], "no-referrer")
            self.assertEqual(headers["Cache-Control"], "no-store")
            self.assertIn("noindex", headers["X-Robots-Tag"])
            self.assertNotIn("googleapis", headers["Content-Security-Policy"])

    def test_booking_http_limit_precedes_body_processing(self):
        handler = Mock(path_only="/api/bookings", headers={"Origin": "http://127.0.0.1:8000", "Content-Length": "10"},
                       client_address=("127.0.0.9", 1))
        with patch("portal_access.allowed", return_value=False), patch("stripe_test.BASE_URL", "http://127.0.0.1:8000"):
            Handler.do_POST(handler)
        self.assertEqual(handler.respond.call_args.args[0], 429)
        handler.rfile.read.assert_not_called()

    def test_admin_account_uses_argon2id_and_https_cookie_is_secure(self):
        from database import transaction
        admin_auth.bootstrap("fixture@example.test", "local fixture password")
        with transaction() as db:
            row = db.execute("SELECT password_hash FROM administrator_accounts").fetchone()
            self.assertTrue(row["password_hash"].startswith("$argon2id$"))
        with patch("stripe_test.BASE_URL", "https://orders.example.test"):
            value = Handler.admin_cookie(Mock(), "test_cookie", "fixture_value")[1]
        for flag in ("Secure", "HttpOnly", "SameSite=Strict", "Path=/admin"):
            self.assertIn(flag, value)
