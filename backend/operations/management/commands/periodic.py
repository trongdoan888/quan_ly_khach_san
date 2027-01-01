import time
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.utils import timezone
from django.core.management.base import BaseCommand

from operations import services
from operations.models import DailyClose


class Command(BaseCommand):
    help = 'Release expired allotments and pull OTA bookings. --loop repeats every 15 minutes.'

    def add_arguments(self, parser):
        parser.add_argument('--loop', action='store_true')

    def handle(self, *args, **options):
        while True:
            released = services.release_expired_allotments()
            services.pull_all()
            services.escalate_approvals()
            yesterday = timezone.localdate() - timedelta(days=1)
            if not DailyClose.objects.filter(date=yesterday).exists():
                try:
                    services.close_day(yesterday)
                except ValidationError as exc:
                    self.stderr.write(f'day close skipped: {exc.messages[0]}')
            self.stdout.write(f'released {released} allotment(s), OTA pull done')
            if not options['loop']:
                return
            time.sleep(900)  # ponytail: a loop instead of Celery + Redis; move there if jobs multiply
