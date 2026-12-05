from django.core.management.base import BaseCommand

from library.services.class_master import sync_classes


class Command(BaseCommand):
    help = ("Fill / refresh the Class table (mdm_class_master) from Classification Master "
            "Noun + Modifier combinations. Also runs automatically when the Class list is requested.")

    def handle(self, *args, **options):
        result = sync_classes()
        self.stdout.write(self.style.SUCCESS(
            f"Classes: {result['total']} active, {result['created']} added, "
            f"{result['updated']} renamed/reactivated, {result['deactivated']} deactivated"))
