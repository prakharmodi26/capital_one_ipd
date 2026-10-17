import os
from getpass import getpass

from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email

from modules.accounts.services import bootstrap_first_admin


class Command(BaseCommand):
    help = (
        "Create the first admin account. Does nothing if an admin already exists. "
        "Values come from BOOTSTRAP_ADMIN_EMAIL, BOOTSTRAP_ADMIN_USERNAME and "
        "BOOTSTRAP_ADMIN_PASSWORD, or are prompted for. The password is never a CLI argument."
    )

    def add_arguments(self, parser):
        parser.add_argument("--email", default=os.environ.get("BOOTSTRAP_ADMIN_EMAIL"))
        parser.add_argument("--username", default=os.environ.get("BOOTSTRAP_ADMIN_USERNAME"))

    def handle(self, *args, email, username, **options):
        email = email or input("Admin email: ").strip()
        username = username or input("Admin username: ").strip()
        try:
            validate_email(email)
        except ValidationError as exc:
            raise CommandError("Enter a valid email address.") from exc
        if not username:
            raise CommandError("A username is required.")

        password = os.environ.get("BOOTSTRAP_ADMIN_PASSWORD")
        if not password:
            password = getpass("Password: ")
            if password != getpass("Password (again): "):
                raise CommandError("Passwords do not match.")

        try:
            user = bootstrap_first_admin(email=email, username=username, password=password)
        except ValidationError as exc:
            raise CommandError("; ".join(exc.messages)) from exc

        if user is None:
            self.stdout.write("An admin already exists. Nothing changed.")
        else:
            self.stdout.write(self.style.SUCCESS(f"Created admin {user.username} <{user.email}>."))
