import time

from django.core.management.base import BaseCommand

from operations import services


class Command(BaseCommand):
    help = 'Release expired allotments and pull OTA bookings. --loop repeats every 15 minutes.'

    def add_arguments(self, parser):
        parser.add_argument('--loop', action='store_true')

    def handle(self, *args, **options):
        while True:
            released = services.release_expired_allotments()
            services.pull_all()
            self.stdout.write(f'released {released} allotment(s), OTA pull done')
            if not options['loop']:
                return
            time.sleep(900)  # ponytail: a loop instead of Celery + Redis; move there if jobs multiply
