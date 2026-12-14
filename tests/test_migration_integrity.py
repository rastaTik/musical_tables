import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import database


class MigrationIntegrityTests(TestCase):
    def setUp(self):
        source = database.ROOT / "migrations"
        root = Path(self.enterContext(TemporaryDirectory()))
        self.folder = root / "migrations"
        shutil.copytree(source, self.folder)
        self.enterContext(patch.object(database, "ROOT", root))

    def test_modified_applied_migration_is_rejected(self):
        path = database.migration_paths()[0]
        path.write_bytes(path.read_bytes() + b"\n-- altered\n")
        with self.assertRaisesRegex(ValueError, "checksum mismatch"):
            database.migration_paths()

    def test_unlisted_migration_is_rejected(self):
        (self.folder / "999_unknown.sql").write_text("SELECT 1;")
        with self.assertRaisesRegex(ValueError, "checksum manifest"):
            database.migration_paths()

    def test_portable_checkpoint_retains_the_013_version(self):
        (self.folder / "013_restricted_local_smtp.sql").unlink(missing_ok=True)
        path = next(p for p in database.migration_paths() if p.name.startswith("013_"))
        self.assertEqual(path.name, "013_restricted_local_smtp.sql")
        self.assertEqual(path.parent.name, "portable")
