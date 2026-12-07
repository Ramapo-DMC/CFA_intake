"""
Create the Admin group and make account email addresses unique.

Uniqueness ignores case and skips blank emails, since accounts without an
email are allowed (they log in with their username).
"""

from django.db import migrations

INDEX = "accounts_user_email_unique_ci"


def create_admin_group(apps, schema_editor):
    Group = apps.get_model("auth", "Group")
    Group.objects.get_or_create(name="Admin")


def check_no_duplicate_emails(apps, schema_editor):
    User = apps.get_model("auth", "User")
    seen = {}
    for pk, username, email in User.objects.exclude(email="").values_list("pk", "username", "email"):
        seen.setdefault(email.strip().lower(), []).append(username)
    dupes = {email: names for email, names in seen.items() if len(names) > 1}
    if dupes:
        lines = "\n".join(f"  {email}: {', '.join(names)}" for email, names in sorted(dupes.items()))
        raise RuntimeError(
            "Email addresses must be unique before this migration can run. "
            "These accounts share an email; change or clear all but one in /admin/ "
            "and run migrate again:\n" + lines
        )


class Migration(migrations.Migration):

    dependencies = [
        ("auth", "0012_alter_user_first_name_max_length"),
    ]

    operations = [
        migrations.RunPython(create_admin_group, migrations.RunPython.noop),
        migrations.RunPython(check_no_duplicate_emails, migrations.RunPython.noop),
        migrations.RunSQL(
            f"CREATE UNIQUE INDEX {INDEX} ON auth_user (LOWER(email)) WHERE email <> ''",
            f"DROP INDEX {INDEX}",
        ),
    ]
