#!/usr/bin/env python3
"""A small contact and follow-up tracker on top of SQLite.

Examples:
    python minicrm.py add "Ada Lovelace" --email ada@example.com --company "Analytical Co"
    python minicrm.py stage 1 meeting
    python minicrm.py note 1 "Asked for a short proposal"
    python minicrm.py note 1 -- "-5% discount"   (use -- before text that starts with a dash)
    python minicrm.py follow-up 1 2026-12-01
    python minicrm.py due
    python minicrm.py list --stage meeting
    python minicrm.py export contacts.csv
    python minicrm.py import contacts.csv
"""
import argparse
import csv
import datetime as dt
import os
import sqlite3
import sys

STAGES = ["lead", "contacted", "meeting", "proposal", "won", "lost"]
DEFAULT_DB = os.environ.get("MINICRM_DB", "minicrm.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS contacts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    email TEXT,
    company TEXT,
    stage TEXT NOT NULL DEFAULT 'lead' CHECK (stage IN ('lead','contacted','meeting','proposal','won','lost')),
    follow_up TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    contact_id INTEGER NOT NULL REFERENCES contacts(id) ON DELETE CASCADE,
    body TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


class CrmError(Exception):
    pass


def connect(path=DEFAULT_DB):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    return conn


def _now():
    return dt.datetime.now().replace(microsecond=0).isoformat(sep=" ")


def _require(conn, contact_id):
    # sqlite raises OverflowError for ids past 64 bits
    if not isinstance(contact_id, int) or not 0 < contact_id < 2**63:
        raise CrmError(f"no contact with id {contact_id}")
    row = conn.execute("SELECT * FROM contacts WHERE id = ?", (contact_id,)).fetchone()
    if row is None:
        raise CrmError(f"no contact with id {contact_id}")
    return row


def _parse_date(text):
    try:
        return dt.date.fromisoformat(text).isoformat()
    except ValueError:
        raise CrmError(f"'{text}' is not a date, use YYYY-MM-DD") from None


def add_contact(conn, name, email=None, company=None):
    if not name or not name.strip():
        raise CrmError("name is required")
    cur = conn.execute(
        "INSERT INTO contacts (name, email, company, created_at) VALUES (?, ?, ?, ?)",
        (name.strip(), (email or "").strip() or None, (company or "").strip() or None, _now()),
    )
    conn.commit()
    return cur.lastrowid


def set_stage(conn, contact_id, stage):
    if stage not in STAGES:
        raise CrmError("stage must be one of: " + ", ".join(STAGES))
    _require(conn, contact_id)
    conn.execute("UPDATE contacts SET stage = ? WHERE id = ?", (stage, contact_id))
    conn.commit()


def add_note(conn, contact_id, body):
    if not body or not body.strip():
        raise CrmError("note is empty")
    _require(conn, contact_id)
    conn.execute(
        "INSERT INTO notes (contact_id, body, created_at) VALUES (?, ?, ?)",
        (contact_id, body.strip(), _now()),
    )
    conn.commit()


def set_follow_up(conn, contact_id, date_text):
    _require(conn, contact_id)
    value = None if date_text == "none" else _parse_date(date_text)
    conn.execute("UPDATE contacts SET follow_up = ? WHERE id = ?", (value, contact_id))
    conn.commit()


def list_contacts(conn, stage=None):
    if stage is not None and stage not in STAGES:
        raise CrmError("stage must be one of: " + ", ".join(STAGES))
    if stage:
        return conn.execute("SELECT * FROM contacts WHERE stage = ? ORDER BY id", (stage,)).fetchall()
    return conn.execute("SELECT * FROM contacts ORDER BY id").fetchall()


def due_follow_ups(conn, today=None):
    today = (today or dt.date.today()).isoformat()
    return conn.execute(
        "SELECT * FROM contacts WHERE follow_up IS NOT NULL AND follow_up <= ? "
        "AND stage NOT IN ('won','lost') ORDER BY follow_up, id",
        (today,),
    ).fetchall()


def show(conn, contact_id):
    contact = _require(conn, contact_id)
    notes = conn.execute(
        "SELECT * FROM notes WHERE contact_id = ? ORDER BY id", (contact_id,)
    ).fetchall()
    return contact, notes


# Spreadsheets run cells starting with these as formulas.
FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def _csv_safe(value):
    if isinstance(value, str) and value[:1] in FORMULA_START:
        return "'" + value
    return value


def _csv_unsafe(value):
    # undo _csv_safe, so an exported file reads back as it was
    if value[:1] == "'" and value[1:2] in FORMULA_START:
        return value[1:]
    return value


def export_csv(conn, path):
    for _, name, db_file in conn.execute("PRAGMA database_list"):
        if name == "main" and db_file and os.path.exists(path) and os.path.samefile(path, db_file):
            raise CrmError("refusing to overwrite the database file with a CSV export")
    rows = list_contacts(conn)
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["id", "name", "email", "company", "stage", "follow_up", "created_at"])
        for r in rows:
            writer.writerow([_csv_safe(v) for v in (r["id"], r["name"], r["email"], r["company"],
                                                    r["stage"], r["follow_up"], r["created_at"])])
    return len(rows)


def import_csv(conn, path):
    """Add contacts from a CSV file with a header row.

    Only a name column is required. Email, company, stage and follow_up are
    used when present and other columns are ignored, so a file written by
    export_csv reads back. A row whose email is already in the database, or
    earlier in the file, is skipped. If any row is bad, nothing is added.
    Semicolons work as separators too, as spreadsheets save them in many locales.
    Returns (added, skipped).
    """
    seen = {r[0].lower() for r in conn.execute("SELECT email FROM contacts WHERE email IS NOT NULL")}
    new, skipped = [], 0
    with open(path, newline="", encoding="utf-8-sig") as handle:
        header = handle.readline()
        handle.seek(0)
        for sep in (",", ";"):
            fields = [f.strip().lower() for f in next(csv.reader([header], delimiter=sep), [])]
            if "name" in fields:
                break
        else:
            raise CrmError("the CSV needs a header row with a 'name' column")
        if len(set(fields)) < len(fields):
            raise CrmError("the CSV header has the same column twice")
        reader = csv.DictReader(handle, delimiter=sep)
        reader.fieldnames = fields
        next(reader.reader)  # the header, already read
        for row in reader:
            where = f"line {reader.line_num}: "
            if None in row:
                raise CrmError(where + "more cells than the header has columns")
            row = {k: _csv_unsafe((v or "").strip()) for k, v in row.items()}
            if not row.get("name"):
                raise CrmError(where + "name is required")
            stage = (row.get("stage") or "lead").lower()
            if stage not in STAGES:
                raise CrmError(where + "stage must be one of: " + ", ".join(STAGES))
            follow_up = row.get("follow_up") or None
            if follow_up:
                try:
                    follow_up = _parse_date(follow_up)
                except CrmError as exc:
                    raise CrmError(where + str(exc)) from None
            email = row.get("email") or None
            if email and email.lower() in seen:
                skipped += 1
                continue
            if email:
                seen.add(email.lower())
            new.append((row["name"], email, row.get("company") or None, stage, follow_up, _now()))
    with conn:
        conn.executemany(
            "INSERT INTO contacts (name, email, company, stage, follow_up, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)", new)
    return len(new), skipped


def _line(r):
    due = r["follow_up"] or "-"
    return f"{r['id']:>3}  {r['name']:<24} {r['stage']:<10} {due:<10} {r['company'] or ''}"


def build_parser():
    p = argparse.ArgumentParser(prog="minicrm", description="A small contact and follow-up tracker.")
    p.add_argument("--db", default=DEFAULT_DB, help="database file (default: minicrm.db or $MINICRM_DB)")
    sub = p.add_subparsers(dest="command", required=True)

    a = sub.add_parser("add", help="add a contact")
    a.add_argument("name")
    a.add_argument("--email")
    a.add_argument("--company")

    s = sub.add_parser("stage", help="change a contact's stage")
    s.add_argument("id", type=int)
    s.add_argument("stage", choices=STAGES)

    n = sub.add_parser("note", help="add a note to a contact")
    n.add_argument("id", type=int)
    n.add_argument("text")

    f = sub.add_parser("follow-up", help="set a follow-up date (YYYY-MM-DD) or 'none'")
    f.add_argument("id", type=int)
    f.add_argument("date")

    l = sub.add_parser("list", help="list contacts")
    l.add_argument("--stage", choices=STAGES)

    sub.add_parser("due", help="contacts whose follow-up is today or overdue")

    sh = sub.add_parser("show", help="show one contact with its notes")
    sh.add_argument("id", type=int)

    e = sub.add_parser("export", help="write all contacts to a CSV file")
    e.add_argument("path")

    i = sub.add_parser("import", help="add contacts from a CSV file with a header row")
    i.add_argument("path")
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        conn = connect(args.db)
        if args.command == "add":
            print(f"added contact {add_contact(conn, args.name, args.email, args.company)}")
        elif args.command == "stage":
            set_stage(conn, args.id, args.stage)
            print(f"contact {args.id} is now '{args.stage}'")
        elif args.command == "note":
            add_note(conn, args.id, args.text)
            print("note added")
        elif args.command == "follow-up":
            set_follow_up(conn, args.id, args.date)
            print("follow-up saved")
        elif args.command == "list":
            for r in list_contacts(conn, args.stage):
                print(_line(r))
        elif args.command == "due":
            rows = due_follow_ups(conn)
            for r in rows:
                print(_line(r))
            if not rows:
                print("nothing due")
        elif args.command == "show":
            contact, notes = show(conn, args.id)
            print(_line(contact))
            if contact["email"]:
                print(f"     {contact['email']}")
            for note in notes:
                print(f"     [{note['created_at']}] {note['body']}")
        elif args.command == "export":
            print(f"wrote {export_csv(conn, args.path)} contacts to {args.path}")
        elif args.command == "import":
            added, skipped = import_csv(conn, args.path)
            print(f"added {added} contact{'' if added == 1 else 's'}"
                  + (f", skipped {skipped} already there" if skipped else ""))
        return 0
    except (CrmError, OSError, sqlite3.Error, UnicodeError, csv.Error) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
