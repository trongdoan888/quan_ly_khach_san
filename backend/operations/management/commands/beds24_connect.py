import secrets

from django.core.management.base import BaseCommand, CommandError

from operations import beds24
from operations.models import OTAConfig
from rooms.models import RoomType


class Command(BaseCommand):
    help = 'Connect to Beds24 with an invite code, or re-check the saved connection.'

    def add_arguments(self, parser):
        parser.add_argument('property_id', help='Beds24 property ID')
        parser.add_argument('invite_code', nargs='?', help='Leave out to re-check the saved connection')

    def handle(self, property_id, invite_code=None, **options):
        config = OTAConfig.objects.filter(source='beds24').first() or OTAConfig(source='beds24')
        config.hotel_id = property_id
        try:
            if invite_code:
                config.api_key = beds24.exchange_invite_code(invite_code)
            if not config.api_key:
                raise CommandError('Give the invite code from Beds24 (Settings > Marketplace > API).')
            config.webhook_secret = config.webhook_secret or secrets.token_urlsafe(24)
            config.save()
            theirs = beds24.Beds24Client(config).room_types()
        except CommandError:
            raise
        except Exception as exc:
            raise CommandError(f'Beds24 did not accept the request: {exc}')
        ours = {name.lower() for name in RoomType.objects.values_list('name', flat=True)}
        self.stdout.write('Connected. Room types on Beds24:')
        for name in theirs.values():
            self.stdout.write(f"  {name}  {'OK' if name.lower() in ours else '<- no room type of this name here'}")
        if not theirs:
            self.stdout.write('  none found: create the rooms on Beds24 and check the property ID')
        self.stdout.write('\nBooking webhook (Beds24 > Settings > Properties > Access), version 2:\n'
                          '  URL:           https://<your public address>/api/ota/beds24/\n'
                          f'  Custom header: X-Webhook-Key: {config.webhook_secret}')
