# Connectrs

Ride sharing and events for Boston College students.

## Sample data for local testing

Your database (`db.sqlite3`) stays on your machine and isn't shared through git. To get the same sample accounts, clubs and events as everyone else:

1. Turn on username login (skips Google OAuth locally). The file is git-ignored.

       cp connectrs/local_settings.py.example connectrs/local_settings.py

2. Apply migrations and load the sample data.

       python manage.py migrate
       python manage.py seed_demo

3. Run the server and log in at `/accounts/login/` as `admin`, `alex`, `jordan`, `priya`, `sam`, `taylor` or `morgan`. The password for all of them is `connectrs123`. `admin` is a superuser and can open `/admin/`.

Run `seed_demo` again any time to reset the sample data. Run `python manage.py seed_demo --remove` to take it out. It only touches the sample accounts and clubs, never anything else in your database.
