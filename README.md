# minicrm

[![test](https://github.com/alidoganerr/minicrm/actions/workflows/test.yml/badge.svg)](https://github.com/alidoganerr/minicrm/actions/workflows/test.yml)

A contact and follow-up tracker in one Python file and one SQLite database. Contacts, a few pipeline stages, notes, and a `due` command that lists who to get back to today.

Stages: `lead`, `contacted`, `meeting`, `proposal`, then `won` or `lost`.

```
python3 minicrm.py add "Ada Lovelace" --email ada@example.com --company "Analytical Co"
python3 minicrm.py stage 1 meeting
python3 minicrm.py note 1 "Asked for a short proposal"
python3 minicrm.py follow-up 1 2026-12-01
python3 minicrm.py due
python3 minicrm.py list --stage meeting
python3 minicrm.py show 1
python3 minicrm.py export contacts.csv
python3 minicrm.py import contacts.csv
```

A few things that aren't obvious:

- `due` shows open contacts whose follow-up date is today or earlier, oldest first. Won and lost contacts never show up there.
- `follow-up 1 none` clears the date.
- A note that starts with a dash needs `--` in front of it: `note 1 -- "-5% discount"`.
- The CSV export puts a quote in front of cells starting with `=`, `+`, `-` or `@`, so a spreadsheet won't treat them as formulas.
- `import` reads a CSV with a header row. Only a `name` column is required; `email`, `company`, `stage` and `follow_up` are used when they're there and other columns are ignored. A file from `export` reads back the same, except for notes, which `export` leaves out.
- A row whose email is already in the database is skipped. Rows without an email aren't checked, so importing the same file twice adds those again.
- If any row is bad (no name, an unknown stage, a date that isn't YYYY-MM-DD, more cells than the header), nothing is added and the error gives the line. Files that use `;` as the separator, as spreadsheets do in many countries, work too.
- The database is `minicrm.db` in the current folder unless you pass `--db` or set `MINICRM_DB`.

You can also use it as a module:

```python
import minicrm as crm

conn = crm.connect("my.db")
cid = crm.add_contact(conn, "Ada Lovelace", "ada@example.com")
crm.set_follow_up(conn, cid, "2026-12-01")
print([row["name"] for row in crm.due_follow_ups(conn)])
```

No users, no email sending, no reminders of its own: run `due` yourself or from cron. Everything stays in the local file.

Run the tests with `python3 -m unittest`.
