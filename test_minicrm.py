import csv
import datetime as dt
import os
import tempfile
import unittest

import minicrm as crm


class CrmTests(unittest.TestCase):
    def setUp(self):
        self.conn = crm.connect(":memory:")

    def test_add_and_list(self):
        first = crm.add_contact(self.conn, "Ada Lovelace", "ada@example.com", "Analytical Co")
        second = crm.add_contact(self.conn, "Grace Hopper")
        rows = crm.list_contacts(self.conn)
        self.assertEqual([r["id"] for r in rows], [first, second])
        self.assertEqual(rows[0]["stage"], "lead")

    def test_name_required(self):
        with self.assertRaises(crm.CrmError):
            crm.add_contact(self.conn, "   ")

    def test_stage_filter(self):
        cid = crm.add_contact(self.conn, "Ada")
        crm.set_stage(self.conn, cid, "meeting")
        self.assertEqual(len(crm.list_contacts(self.conn, "meeting")), 1)
        self.assertEqual(len(crm.list_contacts(self.conn, "lead")), 0)

    def test_bad_stage_or_id(self):
        cid = crm.add_contact(self.conn, "Ada")
        with self.assertRaises(crm.CrmError):
            crm.set_stage(self.conn, cid, "dreaming")
        with self.assertRaises(crm.CrmError):
            crm.set_stage(self.conn, 999, "won")

    def test_note_order(self):
        cid = crm.add_contact(self.conn, "Ada")
        crm.add_note(self.conn, cid, "first")
        crm.add_note(self.conn, cid, "second")
        _, notes = crm.show(self.conn, cid)
        self.assertEqual([n["body"] for n in notes], ["first", "second"])

    def test_empty_note(self):
        cid = crm.add_contact(self.conn, "Ada")
        with self.assertRaises(crm.CrmError):
            crm.add_note(self.conn, cid, "  ")

    def test_due(self):
        today = dt.date(2026, 12, 1)
        overdue = crm.add_contact(self.conn, "Overdue")
        same_day = crm.add_contact(self.conn, "Today")
        later = crm.add_contact(self.conn, "Later")
        closed = crm.add_contact(self.conn, "Closed")
        crm.set_follow_up(self.conn, overdue, "2026-11-25")
        crm.set_follow_up(self.conn, same_day, "2026-12-01")
        crm.set_follow_up(self.conn, later, "2026-12-02")
        crm.set_follow_up(self.conn, closed, "2026-11-01")
        crm.set_stage(self.conn, closed, "won")
        due = crm.due_follow_ups(self.conn, today)
        self.assertEqual([r["name"] for r in due], ["Overdue", "Today"])

    def test_clear_follow_up(self):
        cid = crm.add_contact(self.conn, "Ada")
        crm.set_follow_up(self.conn, cid, "2026-12-01")
        crm.set_follow_up(self.conn, cid, "none")
        self.assertIsNone(crm.show(self.conn, cid)[0]["follow_up"])
        with self.assertRaises(crm.CrmError):
            crm.set_follow_up(self.conn, cid, "next week")

    def test_export(self):
        crm.add_contact(self.conn, "Ada", "ada@example.com", "Analytical Co")
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "out.csv")
            self.assertEqual(crm.export_csv(self.conn, path), 1)
            with open(path, newline="", encoding="utf-8") as handle:
                rows = list(csv.reader(handle))
        self.assertEqual(rows[0][:2], ["id", "name"])
        self.assertEqual(rows[1][1], "Ada")

    def test_export_formulas(self):
        crm.add_contact(self.conn, '=HYPERLINK("http://example.com","x")', "-a@example.com")
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "out.csv")
            crm.export_csv(self.conn, path)
            with open(path, newline="", encoding="utf-8") as handle:
                rows = list(csv.reader(handle))
        self.assertTrue(rows[1][1].startswith("'="))
        self.assertTrue(rows[1][2].startswith("'-"))

    def test_blank_email(self):
        cid = crm.add_contact(self.conn, "Ada", "  ", "")
        row = crm.show(self.conn, cid)[0]
        self.assertIsNone(row["email"])
        self.assertIsNone(row["company"])

    def test_bad_ids(self):
        for bad in (0, -1, 10 ** 30):
            with self.subTest(bad=bad):
                with self.assertRaises(crm.CrmError):
                    crm.show(self.conn, bad)

    def test_cli_errors(self):
        with tempfile.TemporaryDirectory() as folder:
            db = os.path.join(folder, "t.db")
            crm.main(["--db", db, "add", "Ada"])
            self.assertEqual(crm.main(["--db", db, "show", "99999999999999999999999"]), 1)
            self.assertEqual(crm.main(["--db", os.path.join(folder, "no", "such", "t.db"), "list"]), 1)
            self.assertEqual(crm.main(["--db", db, "export", os.path.join(folder, "no", "out.csv")]), 1)
            bad = os.path.join(folder, "bad.db")
            with open(bad, "wb") as handle:
                handle.write(b"this is not a database" * 100)
            self.assertEqual(crm.main(["--db", bad, "list"]), 1)

    def test_export_over_db(self):
        with tempfile.TemporaryDirectory() as folder:
            db = os.path.join(folder, "t.db")
            crm.main(["--db", db, "add", "Ada"])
            self.assertEqual(crm.main(["--db", db, "export", db]), 1)
            self.assertEqual(crm.main(["--db", db, "list"]), 0)

    def test_lone_surrogate(self):
        with tempfile.TemporaryDirectory() as folder:
            db = os.path.join(folder, "t.db")
            self.assertEqual(crm.main(["--db", db, "add", "bad\udcff"]), 1)

    def test_note_with_dash(self):
        with tempfile.TemporaryDirectory() as folder:
            db = os.path.join(folder, "t.db")
            crm.main(["--db", db, "add", "Ada"])
            self.assertEqual(crm.main(["--db", db, "note", "1", "--", "-5% discount"]), 0)
            conn = crm.connect(db)
            self.assertEqual(crm.show(conn, 1)[1][0]["body"], "-5% discount")

    def test_cli(self):
        with tempfile.TemporaryDirectory() as folder:
            db = os.path.join(folder, "t.db")
            self.assertEqual(crm.main(["--db", db, "add", "Ada"]), 0)
            self.assertEqual(crm.main(["--db", db, "stage", "1", "proposal"]), 0)
            self.assertEqual(crm.main(["--db", db, "follow-up", "1", "2020-01-01"]), 0)
            self.assertEqual(crm.main(["--db", db, "due"]), 0)
            self.assertEqual(crm.main(["--db", db, "note", "9", "x"]), 1)


if __name__ == "__main__":
    unittest.main()
