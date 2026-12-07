# CFA_intake

Simple Django + SQLite app for a donation receiving warehouse.

## Features

- Login page for staff users
- Main donation intake form
- Donation log table with search and site filter
- Quantitative report cards:
- filtered result count
- all-time donation count
- last 30 days count
- Site summary table (donations by site)
- Donor memory/autocomplete suggestions by typing donor name or email
- Required notes field on intake

## Tech

- Django 6
- SQLite (`db.sqlite3`)

## Run Locally

```bash
python3 -m pip install django
python3 manage.py migrate
python3 manage.py createsuperuser
python3 manage.py runserver
```

Open:

- `http://127.0.0.1:8000/accounts/login/`

## Configuration

Environment variables are read from a `.env` file next to `manage.py` (or from
the systemd unit's environment on the server).

- `DONATION_VALUE_PER_POUND` – dollar value per pound used to estimate the value
  of in-kind donations from their recorded weight. Defaults to `3.90` if unset.
  The value is computed on read, so changing it re-values every donation.

```
DONATION_VALUE_PER_POUND=3.90
```

## Accounts and roles

- **Staff** log in and record donations at any site. Accounts are not tied to
  a site; everyone picks a site after logging in.
- **Admins** also get an *Admin* menu with *Manage Sites* (add, rename,
  activate/deactivate, delete sites with no donations) and *Manage Staff* (add,
  edit, delete people, send invites and reset links, set passwords).
- **Superusers** can do everything and are invisible in *Manage Staff*. They
  can still use Django's `/admin/`.

People log in with their username or email. Emails are unique (ignoring case).
New people with an email get an invite through Brevo with a link to set their
password; links last 7 days and work once. People without an email can't reset
their own password; an admin sets it for them.

To bootstrap, create a superuser, log in, and make the first admin in
*Admin › Manage Staff*.

## Main Routes

- Login: `/accounts/login/`
- Forgot password: `/accounts/forgot-password/`
- Manage sites (admins): `/manage/sites/`
- Manage staff (admins): `/manage/staff/`
- New donation intake: `/donations/new/`
- Donation log and reports: `/donations/log/`
- Donor suggestion endpoint: `/api/donor-suggestions/?q=<text>`
