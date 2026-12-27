from django.core.management.base import BaseCommand

from myapp.pump_prices import update_all


class Command(BaseCommand):
    help = 'Reads the official diesel prices now. The app also does this by itself once a day while people use it.'

    def handle(self, *args, **options):
        for name, count in update_all().items():
            self.stdout.write(f'{name}: {"not updated, the last prices stay" if count is None else f"{count} prices"}')
