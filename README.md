# minicrm

A contact and follow-up tracker that fits in one Python file and one SQLite database. Nothing to install beyond Python 3.9+.

I wanted to keep track of who I'd talked to and when to get back to them, and a spreadsheet kept getting out of date. This is what I ended up with: contacts, a few pipeline stages, notes, and a `due` command that tells you who to follow up with today.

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
```

A few things that aren't obvious:

- `due` shows open contacts whose follow-up date is today or earlier, oldest first. Won and lost contacts never show up there.
- `follow-up 1 none` clears the date.
- A note that starts with a dash needs `--` in front of it: `note 1 -- "-5% discount"`.
- The CSV export puts a quote in front of cells starting with `=`, `+`, `-` or `@`, so a spreadsheet won't treat them as formulas.
- The database is `minicrm.db` in the current folder unless you pass `--db` or set `MINICRM_DB`.

You can also use it as a module:

```python
import minicrm as crm

conn = crm.connect("my.db")
cid = crm.add_contact(conn, "Ada Lovelace", "ada@example.com")
crm.set_follow_up(conn, cid, "2026-12-01")
print([row["name"] for row in crm.due_follow_ups(conn)])
```

It's not a real CRM. There are no users, it doesn't send email and it won't remind you of anything unless you run `due` yourself (or from cron). Everything stays in the local file.

Tests: `python3 -m unittest`

Ali Doğaner. MIT licensed.
