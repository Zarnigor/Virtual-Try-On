import os
from celery import Celery
from celery.signals import worker_process_init

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "tryon_studio.settings.local")

app = Celery("tryon_studio")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()


@worker_process_init.connect
def preload_rembg(**_):
    """Speed (2026-11-30): each worker process loads the garment (settings.REMBG_MODEL) and body (u2net_human_seg)
    rembg models at start, so the first upload a process gets does not pay the model load. REMBG_PRELOAD=0: off."""
    if os.environ.get("REMBG_PRELOAD", "1") != "1":
        return
    import logging
    log = logging.getLogger(__name__)
    try:
        from apps.avatars.prep import body_session
        from apps.jobs.tasks import _rembg_session
        _rembg_session()
        body_session()
    except Exception:  # never stop the worker: the lazy load still happens on the first job
        log.exception("rembg preload failed")
