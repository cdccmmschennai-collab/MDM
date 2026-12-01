from django.core.management.base import BaseCommand
from django.db import transaction

from core.models import Page, Role, RolePermission
from core.role_matrix import seed


class Command(BaseCommand):
    help = ("Create the default roles (Admin, Project Manager, Team Leader, Catalogue Engineer), "
            "all screens, and missing permission rows from core/role_matrix.py.")

    def add_arguments(self, parser):
        parser.add_argument(
            "--reset", action="store_true",
            help="Overwrite existing permission flags with the default matrix.",
        )

    def handle(self, *args, **options):
        with transaction.atomic():
            seed(Role, Page, RolePermission, reset=options["reset"])
        for role in Role.objects.order_by("id"):
            count = RolePermission.objects.filter(role=role).count()
            self.stdout.write(f"{role.name:<20} admin={role.is_admin!s:<5} permission rows={count}")
        self.stdout.write(self.style.SUCCESS(f"Pages: {Page.objects.count()}"))
