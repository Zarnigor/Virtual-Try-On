"""Clone a garment with different real sizes (fit check calibration data, docs/11 "Calibration").

    docker compose exec -T backend python manage.py clone_garment --id 28 \
        --sizes '{"chest_width": 50, "length": 70, "shoulder_width": 44}' [--name "..."] [--stretch true|false] [--dry-run]

The clone is a NEW garment (garment images are immutable, docs/02 rule 4): the cleaned image is copied into a new
file (never a shared path, so deleting one garment never deletes the other's image); landmarks, type, fit_mode,
gender, visibility, status, owner (catalog stays catalog), ai_skipped and lighting_flattened (both describe the image)
are copied. thumb / width / height come from the image itself. Set: `sizes` (validated with
apps/garments/size_checks.py, the API rules; invalid -> nothing is created), `stretch` (default: copied), `name`
(default: "<source name> (copy)"). Never copied: original_image, outfits, jobs (reports do not exist yet).
Prints the new garment id.
"""
import copy
import json
import os

from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.garments.models import Garment
from apps.garments.size_checks import SizesInvalid, validate_sizes

BOOLS = {"true": True, "false": False}


class Command(BaseCommand):
    help = "Clone a garment (new image file) with the given sizes."

    def add_arguments(self, parser):
        parser.add_argument("--id", type=int, required=True, help="source garment id")
        parser.add_argument("--sizes", required=True, help="JSON object with the clone's sizes (cm, flat-lay)")
        parser.add_argument("--name", help='default: "<source name> (copy)"')
        parser.add_argument("--stretch", choices=sorted(BOOLS), help="default: the source's value")
        parser.add_argument("--dry-run", action="store_true", help="validate and print, create nothing")

    def handle(self, *args, id, sizes, name=None, stretch=None, dry_run=False, **options):
        source = Garment.objects.filter(pk=id).first()
        if source is None:
            raise CommandError(f"garment {id} not found")
        if not source.image:
            raise CommandError(f"garment {id} has no cleaned image")
        try:
            parsed = json.loads(sizes)
        except ValueError as e:
            raise CommandError(f"--sizes is not valid JSON: {e}")
        try:
            validate_sizes(source.type, parsed)
        except SizesInvalid as e:
            raise CommandError(f"nothing created; invalid sizes ({source.type}): {e.detail}")
        try:
            data = source.image.read()
        except OSError as e:
            raise CommandError(f"cannot read the image of garment {id}: {e}")
        finally:
            source.image.close()

        max_len = Garment._meta.get_field("name").max_length
        name = (name if name is not None else f"{source.name or source.type} (copy)")[:max_len]
        stretch = source.stretch if stretch is None else BOOLS[stretch]
        owner = source.owner.email if source.owner_id else "catalog"
        self.stdout.write(f"source garment {source.pk} ({source.type}, {owner}): sizes={source.sizes} "
                          f"stretch={source.stretch}")
        self.stdout.write(f'clone: name="{name}" sizes={parsed} stretch={stretch}')
        if dry_run:
            self.stdout.write("dry run: nothing created")
            return

        clone = Garment(
            owner_id=source.owner_id, name=name, type=source.type, landmarks=copy.deepcopy(source.landmarks),
            visibility=source.visibility, status=source.status, fit_mode=source.fit_mode, gender=source.gender,
            sizes=parsed, stretch=stretch, ai_skipped=source.ai_skipped,
            lighting_flattened=source.lighting_flattened,
        )
        ext = os.path.splitext(source.image.name)[1] or ".png"
        clone.image.save(f"clone_of_{source.pk}{ext}", ContentFile(data), save=False)  # storage picks a new name
        try:
            with transaction.atomic():
                clone.save()
        except Exception:
            clone.image.storage.delete(clone.image.name)  # no orphan file when the row cannot be written
            raise
        self.stdout.write(f"created garment {clone.pk}")
