from getpass import getpass

from django.contrib.auth import authenticate
from django.core.management.base import BaseCommand, CommandError

from accounts.models import User


class Command(BaseCommand):
    help = "Grant platform administration to your existing account from the trusted service shell."

    def add_arguments(self, parser):
        parser.add_argument("username")

    def handle(self, username, **options):
        user = authenticate(username=username.strip().lower(), password=getpass("Your arcade password: "))
        if user is None:
            raise CommandError("Check the username and password for your active arcade account.")
        User.objects.filter(pk=user.pk, is_active=True).update(is_staff=True, is_superuser=True)
        self.stdout.write(self.style.SUCCESS(f"{user.username} can now administer the arcade at /admin/."))
