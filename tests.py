#!/usr/bin/env python3
"""Quick checks with the recorded pictures. Uses temporary copies: your decks and matches are never touched.

  python3 tests.py"""
import json, os, pathlib, shutil, tempfile, unittest
os.environ["QT_QPA_PLATFORM"] = "offscreen"
import numpy as np
from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
import tracker, watch
from history import History, record, load
from counter import Counter
from leader import MINE, Leaders
from readname import Names

HERE = pathlib.Path(__file__).resolve().parent
SETTINGS = tempfile.TemporaryDirectory()  # not your own window size
tracker.QSettings.setPath(tracker.QSettings.NativeFormat, tracker.QSettings.UserScope, SETTINGS.name)
MATCH = HERE / "recordings/2026-12-29_00-49-26"
# what the AI really played, from Gwent's own log (its first card was not recorded)
REAL = ["Bruxa", "The Beast", "Drowner", "Drowner", "Endrega Larva", "Nekker Warrior", "Wyvern", "Bruxa", "Wild Hunt Rider",
        "Whispess", "Griffin", "Protofleder", "Imlerith's Wrath", "Imlerith"]
app = tracker.QApplication([])


@unittest.skipUnless(MATCH.exists(), "the recording is gone")
class Pictures(unittest.TestCase):
    def test_names(self):
        names = Names(HERE / "decks.json")
        read = [names.read(Image.open(f))[0] for f in sorted(MATCH.glob("*shown.jpg"))]
        self.assertEqual([r[0] for r in read if r], REAL)
        for f in sorted(MATCH.glob("*board.jpg"))[::3]: self.assertIsNone(names.read(Image.open(f))[0], f.name)

    def test_counter(self):
        for width in (2560, 1920, 1280):
            for f in sorted(MATCH.glob("*.jpg")):
                im = Image.open(f).convert("RGB")
                n = Counter().read(np.asarray(im.resize((width, width * 9 // 16), Image.Resampling.LANCZOS)))
                want = {"006": 8, "029": None}.get(f.name[:3], int(f.name.split("to")[1].split("-")[0]))  # 006: next card already played
                self.assertEqual(n, want, (f.name, width))


    def test_leaders(self):
        see, names = Leaders(), json.loads((HERE / "decks.json").read_text())["cards"]
        for width in (2560, 1920, 1280):
            for f in sorted(MATCH.glob("*.jpg"))[width // 640 % 2::2]:
                im = Image.open(f).convert("RGB"); a = np.asarray(im.resize((width, width * 9 // 16), Image.Resampling.LANCZOS))
                got = [names[i]["name"] if i else None for i in (see.read(see.cut(a)), see.read(see.cut(a, MINE)))]
                self.assertEqual(got, [None, None] if f.name[:3] == "029" else ["Fruits of Ysgith", "Onslaught"], (f.name, width))


class Logs(unittest.TestCase):
    def test_other_library(self):
        """Gwent in a second Steam library is found through Steam's own list."""
        import trigger
        with tempfile.TemporaryDirectory() as t:
            steam, other = pathlib.Path(t) / "Steam", pathlib.Path(t) / "Other drive"
            (steam / "steamapps").mkdir(parents=True); (other / trigger.IN_STEAM).mkdir(parents=True)
            (steam / "steamapps/libraryfolders.vdf").write_text(f'"0"\n{{\n\t"path"\t\t"{steam}"\n}}\n"1"\n{{\n\t"path"\t\t"{other}"\n}}')
            self.assertEqual(trigger.find_logs([steam]), str(other / trigger.IN_STEAM))
            self.assertTrue(trigger.find_logs([pathlib.Path(t) / "none"]))  # no Steam: a path, not a crash


class Hand(unittest.TestCase):
    def play(self, *numbers):
        """Show each number three times, a second apart. Returns the picture reasons and when the hand 'rose'."""
        c, jobs, rose, t = Counter(), [], [], 0
        c.read = lambda img: img
        for n in numbers:
            for _ in range(3):
                t += 1; jobs += [j for j in c.see(t, n) if j.endswith("shown")]
                if c.rose: rose.append(n); c.rose = False
        return jobs, rose

    def setUp(self):
        import counter
        self.addCleanup(setattr, counter, "flash", counter.flash); counter.flash = lambda img: 0

    def test_plays(self):
        self.assertEqual(self.play(10, 9, 8), (["10to9-shown", "9to8-shown"], []))
        self.assertEqual(self.play(9), (["10to9-shown"], []))       # the 10 was never seen
        self.assertEqual(self.play(7, 10, 9), (["10to9-shown"], [7]))  # new round: only the drop counts, not the 10
        self.assertEqual(self.play(7, 9), ([], [7, 9]))              # new round, first card already played
        self.assertEqual(self.play(4), ([], [4]))                    # started in the middle of a match


class Window(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.addCleanup(setattr, tracker, "HERE", tracker.HERE)
        shutil.copy(HERE / "decks.json", self.tmp.name); tracker.HERE = pathlib.Path(self.tmp.name)
        self.w = tracker.Tracker(); self.addCleanup(self.w.close)

    def card(self, name, time): self.w.event(dict(type="card", name=name, id=self.w.by_name[name.lower()], time=time, hand="x")); self.w.show_all()
    def drawing_errors(self, *windows):
        """Errors while painting do not stop the app, so catch them here."""
        import sys
        errors, old = [], sys.excepthook
        sys.excepthook = sys.unraisablehook = lambda *a: errors.append(str(a))
        try:
            for w in windows: w.grab()
        finally: sys.excepthook, sys.unraisablehook = old, sys.__unraisablehook__
        return errors
    def saved(self): return [json.loads(f.read_text()) for f in sorted((tracker.HERE / "matches").glob("*.json"))]
    def leader(self, name): self.w.pick_leader(next(i for i, c in self.w.db.cards.items() if c["type"] == "leader" and c["name"] == name.split(": ")[1]))
    def title(self): return self.w.header.now[0]

    def test_two_matches(self):
        self.addCleanup(setattr, tracker, "now", tracker.now); tracker.now = lambda: "00:07:00"
        self.card("Bruxa", "23:58:00"); self.w.event(dict(type="start", time="23:55:00"))
        self.card("Wyvern", "00:03:00"); self.w.event(dict(type="ai", name="Bruxa", id="202234", time="23:58:00"))
        self.w.event(dict(type="end", time="00:05:00"))
        self.leader("Monsters: Force of Nature")  # picked for the next match
        self.card("Griffin", "00:09:00"); self.w.event(dict(type="start", time="00:06:00"))
        a, b = self.saved()
        self.assertEqual([p["name"] for p in a["played"]], ["Bruxa", "Wyvern"]); self.assertEqual(a["score"]["extra"], ["Wyvern"])
        self.assertEqual([p["name"] for p in b["played"]], ["Griffin"])
        self.assertEqual((a["leader"], b["leader"]), (None, "Force of Nature"))

    def test_seen_leader(self):
        see = lambda i, t: self.w.event(dict(type="leader", id=i, time=t))
        see("202117", "12:00:00"); self.w.show_all(); self.assertEqual(self.title(), "Monsters")
        self.card("Bruxa", "12:01:00"); see("202117", "12:09:00")
        see("202116", "12:12:00")                          # the next opponent, before the late log says the match ended
        self.w.event(dict(type="end", time="12:10:00")); self.w.show_all()
        self.assertEqual((self.saved()[0]["leader"], self.title(), len(self.w.plays)), ("Fruits of Ysgith", "Northern Realms", 0))
        self.leader("Northern Realms: Uprising"); see("202116", "12:13:00"); self.assertEqual(self.w.led, "202574")
        self.w.pick_leader(None); self.assertEqual(self.w.led, "202116")  # back to what the tracker saw

    def test_history(self):
        line = "01:22:39.722 [Normal][1][Tools] [Engagement] [Engagement] Engagement requested: [Engagement: DecisionPoint=matchEnded, parameters[faction]=NorthernKingdom, parameters[result]=Lose]"
        mine, result = watch.RESULT.search(line).groups()
        self.card("Bruxa", "12:00:00"); self.card("Griffin", "12:30:00")  # the next match has begun when the log arrives
        self.w.event(dict(type="result", mine=mine, result=result, time="12:20:00")); self.w.event(dict(type="end", time="12:20:08"))
        self.w.event(dict(type="start", time="12:29:00")); self.w.event(dict(type="result", mine="Skellige", result="Win", time="12:40:00"))
        self.w.event(dict(type="end", time="12:40:08")); self.assertIn("You won.", self.w.status)
        self.assertEqual([(m["mine"], m["result"], len(m["played"])) for m in self.saved()], [("Northern Realms", "Lose", 1), ("Skellige", "Win", 1)])
        (self.w.folder / "broken.json").write_text("{")
        self.assertEqual(record(load(self.w.folder), "faction"), {"Monsters": (1, 1)})
        self.w.show_history(); self.assertEqual((self.w.history.title.text(), self.w.history.summary.text()), ("50% won", "2 matches, 1 won, 1 lost"))
        self.w.history.list.topLevelItem(0).setExpanded(True)
        self.assertEqual(self.drawing_errors(self.w.history, self.w), [])

    def test_copies_on_one_line(self):
        self.card("Bruxa", "12:00:00"); names = [self.w.left.topLevelItem(n).text(0) for n in range(self.w.left.topLevelItemCount())]
        self.assertTrue(any(n.endswith(" ×2") for n in names))
        for n in names: self.assertFalse(n.endswith(" ×2") and n[:-3] + " (2nd copy)" in names, n)

    def test_last_card_read_after_the_end(self):
        self.card("Bruxa", "12:00:00"); self.w.event(dict(type="end", time="12:10:00")); self.card("Griffin", "12:09:59")
        self.assertEqual([len(m["played"]) for m in self.saved()], [2])
        self.card("Wyvern", "12:15:00"); self.assertEqual([len(m["played"]) for m in self.saved()], [2, 1])

    def test_title_bar(self):
        self.w.show(); tools = {t.kind: t for t in self.w.findChildren(tracker.look.Tool)}
        tools["max"].click(); self.assertTrue(self.w.isMaximized()); tools["max"].click(); self.assertFalse(self.w.isMaximized())
        tools["min"].click(); self.assertTrue(self.w.isMinimized()); tools["close"].click(); self.assertFalse(self.w.isVisible())

    def test_remove_cross(self):
        self.w.show(); self.card("Bruxa", "12:00:00"); self.card("Wyvern", "12:01:00"); QTest.qWait(20)
        at = self.w.played.visualItemRect(self.w.played.topLevelItem(0)); view = self.w.played.viewport()
        QTest.mouseClick(view, Qt.LeftButton, pos=at.center()); self.assertEqual(len(self.w.plays), 2)
        QTest.mouseClick(view, Qt.LeftButton, pos=at.topRight() + tracker.look.QPointF(-12, 12).toPoint())
        self.assertEqual([p["name"] for p in self.w.plays], ["Bruxa"])

    @unittest.skipUnless((HERE / "leaders").exists(), "the leader pictures are not in the public copy")
    def test_every_leader_has_a_picture(self):
        for i, c in self.w.db.cards.items():
            if c["type"] == "leader": self.assertFalse(tracker.look.leader_picture(i).isNull(), c["name"])

    def test_late_start(self):
        """The log is late: the start arrives after the first card of the next match, without an end."""
        self.card("Bruxa", "12:00:00"); self.card("Griffin", "12:30:00"); self.w.event(dict(type="start", time="12:29:00"))
        self.assertEqual([[p["name"] for p in m["played"]] for m in self.saved()], [["Bruxa"], ["Griffin"]])

    def test_leader(self):
        self.leader("Skellige: " + next(c["name"] for c in self.w.db.cards.values() if c["type"] == "leader" and c["faction"] == "SK"))
        self.assertEqual(self.title(), "Skellige"); self.assertGreater(self.w.left.topLevelItemCount(), 5)
        self.w.clear(); self.assertEqual(self.w.left.topLevelItemCount(), 0); self.assertIsNone(self.w.led)

    def test_add_and_remove(self):
        self.w.show(); self.card("Bruxa", "12:00:00")
        self.w.played.topLevelItem(0).setSelected(True); self.card("Wyvern", "12:01:00")
        self.assertEqual([i.text(0) for i in self.w.played.selectedItems()], ["Bruxa"])
        self.w.open_add(); QTest.keyClicks(self.w.add, "griffin"); QTest.keyClick(self.w.add, Qt.Key_Return); QTest.qWait(20)
        self.assertEqual([p["name"] for p in self.w.plays], ["Bruxa", "Wyvern", "Griffin"]); self.assertEqual(self.w.add.text(), "")
        self.w.remove_card(); self.assertEqual([p["name"] for p in self.w.plays], ["Wyvern", "Griffin"])
        QTest.keyClicks(self.w.add, "nonsense"); QTest.keyClick(self.w.add, Qt.Key_Return)
        self.assertEqual(len(self.w.plays), 2); self.assertIn("No card is called", self.w.status)

    def test_new_decks(self):
        old = (tracker.HERE / "decks.json").read_bytes()
        for bad in (b"", b"<html>", b"{}", b"[]", json.dumps(dict(json.loads(old), decks=[], scrapedAt="2099-01-01T")).encode()):
            self.w.new_decks(bad); self.assertIn("Kept the old", self.w.status); self.assertEqual((tracker.HERE / "decks.json").read_bytes(), old)
        self.w.new_decks(old); self.assertIn("already have", self.w.status)
        self.w.new_decks(json.dumps(dict(json.loads(old), scrapedAt="2099-01-01T")).encode()); self.assertIn("updated to 2099", self.w.status)
        self.assertEqual((tracker.HERE / "decks.previous.json").read_bytes(), old); self.assertFalse((tracker.HERE / "decks.new.json").exists())

    def test_reader_crash(self):
        (tracker.HERE / "watch.py").write_text("raise RuntimeError('broken')")
        self.w.toggle(); self.assertTrue(self.w.proc.waitForFinished(5000)); app.processEvents()
        self.assertIn("RuntimeError: broken", self.w.status)


if __name__ == "__main__":
    unittest.main()
