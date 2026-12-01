"""manage.py clone_garment (fit check calibration data, docs/11 "Calibration")."""
import json
from io import StringIO

from django.core.files.base import ContentFile
from django.core.management import call_command
from django.core.management.base import CommandError

from apps.garments.models import Garment
from apps.outfits.models import Outfit
from apps.testing import MediaTestCase, png_bytes

TSHIRT = {"chest_width": 52, "length": 70, "shoulder_width": 46}
SMALLER = {"chest_width": 48, "length": 68, "shoulder_width": 42}
LM = {"shoulder": {"y": 5, "left_x": 5, "right_x": 55}, "hem": {"y": 110, "left_x": 8, "right_x": 52}}


class CloneGarmentTests(MediaTestCase):
    def setUp(self):
        super().setUp()
        self.user = self.make_user()
        self.src = self.garment(owner=self.user, name="Qora futbolka", fit_mode="keep_shape", gender="male",
                                visibility="public", status="approved", stretch=True, lighting_flattened=True)

    def garment(self, **kw):
        g = Garment(type="tshirt", landmarks=LM, sizes=TSHIRT, **kw)
        g.image.save("g.png", ContentFile(png_bytes(color=(10, 20, 30, 255))), save=False)
        g.original_image.save("o.png", ContentFile(png_bytes()), save=False)
        g.save()
        return g

    def run_cmd(self, *args, sizes=SMALLER):
        out = StringIO()
        call_command("clone_garment", "--id", str(self.src.pk), "--sizes", json.dumps(sizes) if isinstance(sizes, dict)
                     else sizes, *args, stdout=out)
        return out.getvalue()

    def clone(self):
        return Garment.objects.exclude(pk=self.src.pk).get()

    def test_clone_copies_the_fields_and_gets_its_own_image_file(self):
        out = self.run_cmd()
        c = self.clone()
        self.assertIn(f"created garment {c.pk}", out)
        self.assertNotEqual(c.image.name, self.src.image.name)
        self.assertTrue(self.exists(c.image) and self.exists(self.src.image))
        self.assertEqual(c.image.read(), self.src.image.read())
        self.assertEqual(c.landmarks, self.src.landmarks)
        for f in ("owner_id", "type", "fit_mode", "gender", "visibility", "status", "lighting_flattened", "ai_skipped"):
            self.assertEqual(getattr(c, f), getattr(self.src, f), f)
        self.assertEqual((c.sizes, c.stretch, c.name), (SMALLER, True, "Qora futbolka (copy)"))
        self.assertFalse(c.original_image)
        self.assertEqual((c.image.width, c.image.height), (self.src.image.width, self.src.image.height))

    def test_deleting_the_source_keeps_the_clone_image(self):
        self.run_cmd()
        c = self.clone()
        src_file = self.src.image.name
        self.src.delete()
        self.assertFalse(c.image.storage.exists(src_file))
        self.assertTrue(self.exists(c.image))

    def test_landmarks_are_a_copy_not_shared(self):
        self.run_cmd()
        c = self.clone()
        c.landmarks["shoulder"]["y"] = 99
        c.save()
        self.src.refresh_from_db()
        self.assertEqual(self.src.landmarks["shoulder"]["y"], 5)

    def test_name_stretch_options_and_catalog_owner(self):
        self.run_cmd("--name", "Tor variant", "--stretch", "false")
        c = self.clone()
        self.assertEqual((c.name, c.stretch), ("Tor variant", False))
        catalog = self.garment(owner=None, visibility="public", status="approved")
        call_command("clone_garment", "--id", str(catalog.pk), "--sizes", json.dumps(SMALLER), stdout=StringIO())
        cc = Garment.objects.exclude(pk__in=[self.src.pk, c.pk, catalog.pk]).get()
        self.assertIsNone(cc.owner_id)
        self.assertEqual(cc.name, "tshirt (copy)")  # source without a name

    def test_no_outfits_or_original_copied(self):
        outfit = Outfit.objects.create(user=self.user)
        outfit.garments.add(self.src)
        self.run_cmd()
        self.assertEqual(self.clone().outfits.count(), 0)
        self.assertEqual(self.src.outfits.count(), 1)

    def test_invalid_sizes_create_nothing(self):
        files_before = sorted(self.src.image.storage.listdir("garments")[1])
        for sizes in ({**SMALLER, "chest_width": 10}, {"chest_width": 48}, {**SMALLER, "inseam": 80}, "{bad", "[]"):
            with self.subTest(sizes=sizes), self.assertRaises(CommandError):
                self.run_cmd(sizes=sizes)
        self.assertEqual(Garment.objects.count(), 1)
        self.assertEqual(sorted(self.src.image.storage.listdir("garments")[1]), files_before)

    def test_unknown_id_is_an_error(self):
        with self.assertRaises(CommandError):
            call_command("clone_garment", "--id", "999999", "--sizes", json.dumps(SMALLER), stdout=StringIO())

    def test_dry_run_creates_nothing(self):
        files_before = sorted(self.src.image.storage.listdir("garments")[1])
        out = self.run_cmd("--dry-run")
        self.assertIn("dry run: nothing created", out)
        self.assertEqual(Garment.objects.count(), 1)
        self.assertEqual(sorted(self.src.image.storage.listdir("garments")[1]), files_before)
