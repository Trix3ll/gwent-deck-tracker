#!/usr/bin/env python3
"""Gwent opponent tracker: shows the cards your opponent played, the closest known decks and what is probably left.

  python3 tracker.py

It only looks at the Gwent window you share. It saves no pictures and never touches the game.
Each match's card list is saved in the matches folder."""
import collections, datetime, json, pathlib, shutil, sys, tempfile, urllib.parse
from PySide6.QtCore import QProcess, QSettings, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QDesktopServices, QIcon, QKeySequence
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import (QApplication, QCompleter, QLabel, QLineEdit, QMenu, QPushButton,
                               QVBoxLayout)
import look
from decks import FACTIONS, Decks
from history import WORD, History
from look import CHANCE, COLOUR, NOTE, NUMBER, PICTURE, RARITY, RIGHT, SECOND, STYLE

HERE = pathlib.Path(__file__).resolve().parent
SITE = "https://el8ted.github.io/gwentdecksearch/"
NEWEST = "https://raw.githubusercontent.com/el8ted/gwentdecksearch/HEAD/data/decks.json"
DECK = 25
IN_LOG = {"NorthernKingdom": "Northern Realms", "Monster": "Monsters", "Scoiatael": "Scoia'tael"}  # faction names in Gwent's log


def seconds(clock):
    h, m, s = clock.split(":")
    return int(h) * 3600 + int(m) * 60 + int(s)


def after(clock, begin):
    """Is this clock time at or after the other one? Also right around midnight."""
    return (seconds(clock) - seconds(begin)) % 86400 < 43200


def now():
    return datetime.datetime.now().strftime("%H:%M:%S")


class Tracker(look.Window):
    def __init__(self, test=None):
        super().__init__("Gwent Deck Tracker")
        self.db, self.test = Decks(HERE / "decks.json"), test
        self.folder = pathlib.Path(tempfile.mkdtemp()) if test else HERE / "matches"
        self.buffer, self.errors, self.stopping, self.hand, self.shown = b"", b"", False, None, 0
        self.fresh()
        self.settings = QSettings("gwent-deck-tracker", "window")
        size = self.settings.value("size")
        self.resize(size if isinstance(size, QSize) else QSize(440, 900))
        self.setMinimumSize(360, 680)

        self.header = look.Header(); self.header.clicked.connect(self.open_leaders)
        self.light, self.note = look.Light(), QLabel(objectName="note", wordWrap=True)
        self.played = look.Rows("Cards show up here as your opponent plays them.", removable=True)
        self.left = look.Rows("After the leader or the first card, the cards they probably still have are listed here.")
        self.decks = look.Rows("Known decks that fit what you have seen.", hand=True)
        self.played.remove.connect(self.remove_card)
        self.decks.itemClicked.connect(lambda i: QDesktopServices.openUrl(QUrl(i.data(0, Qt.UserRole))))
        self.played_count, self.left_count = QLabel(objectName="count"), QLabel(objectName="count")
        self.add = QLineEdit(placeholderText="Type a card name", clearButtonEnabled=True, visible=False)
        self.add.returnPressed.connect(self.add_card)
        self.adding = QPushButton("+ Add card", objectName="quiet", toolTip="Add a card the tracker missed", clicked=self.open_add)
        QAction(self, shortcut=QKeySequence(Qt.Key_Delete), triggered=self.remove_card).setParent(self.played)
        self.start = QPushButton("Start watching", objectName="main", clicked=self.toggle)
        self.reset = QPushButton("New match", toolTip="Clear the lists. Saved matches stay in the history.", clicked=self.clear)
        self.leaders, more = QMenu(self), QMenu(self)
        more.addAction("Match history", self.show_history)
        self.search = more.addAction("Search these cards online", self.open_search)
        more.addSeparator()
        self.renew = more.addAction("Update deck list", self.download)
        self.more = QPushButton("More", objectName="quiet", clicked=self.open_more); self.menu = more
        self.net = QNetworkAccessManager(self)

        head = lambda text: QLabel(text, objectName="head")
        box = QVBoxLayout(self); box.setContentsMargins(look.SIDE, 8, look.SIDE, 16); box.setSpacing(6)
        box.addLayout(self.bar(self.more)); status = look.line(self.light, self.note); status.setStretch(1, 1); box.addLayout(status)
        box.addWidget(self.header); box.addSpacing(8)
        box.addLayout(look.line(head("Played"), self.played_count, None, self.adding)); box.addWidget(self.add); box.addWidget(self.played, 5)
        box.addSpacing(8); box.addLayout(look.line(head("Probably left"), self.left_count, None)); box.addWidget(self.left, 6)
        box.addSpacing(8); box.addLayout(look.line(head("Closest decks"), None)); box.addWidget(self.decks, 4)
        box.addSpacing(6); foot = look.line(self.start, self.reset); foot.setStretch(0, 1); box.addLayout(foot)

        self.proc = QProcess(self)
        self.proc.readyReadStandardOutput.connect(self.incoming)
        self.proc.readyReadStandardError.connect(self.complaint)
        self.proc.finished.connect(self.stopped)
        self.fill_choices(); self.start.setFocus()
        self.status = f"Ready. Decks from {self.db.scraped}."
        self.show_all()

    def fill_choices(self):
        """Leaders and card names, from the deck list in use."""
        self.leaders.clear(); self.leaders.addAction("Let the tracker see it", lambda: self.pick_leader(None)); self.leaders.addSeparator()
        for fac, name in FACTIONS.items():
            menu = self.leaders.addMenu(look.dot(look.FACTION[fac]), name)
            for c, i in sorted((c["name"], i) for i, c in self.db.cards.items() if c["type"] == "leader" and c["faction"] == fac):
                menu.addAction(QIcon(look.leader_picture(i)), c, lambda i=i: self.pick_leader(i))
        self.by_name = {c["name"].lower(): i for i, c in self.db.cards.items() if c["type"] not in ("leader", "stratagem")}
        names = QCompleter(sorted(self.db.cards[i]["name"] for i in self.by_name.values()), self)
        names.setCaseSensitivity(Qt.CaseInsensitive); names.setFilterMode(Qt.MatchContains)
        names.popup().setStyleSheet(STYLE)
        self.add.setCompleter(names)

    # --- one match, saved after every change ---
    def fresh(self, plays=(), unread=(), removed=()):
        self.plays, self.unread, self.removed, self.ai = list(plays), list(unread), list(removed), []
        self.sights = []  # leaders seen or picked by hand: dict(id, first, last, hand)
        self.begun, self.ended, self.file, self.result = None, None, None, None

    @property
    def led(self):
        """The opponent's leader, or None."""
        return self.sights[-1]["id"] if self.sights else None

    def split(self, clock):
        """Cards from before this clock time stay with the old match, the rest start a new one."""
        lists = (self.plays, self.unread, self.removed)
        new = [[p for p in l if after(p["time"], clock)] for l in lists]
        old = [[p for p in l if not after(p["time"], clock)] for l in lists]
        file, sights = self.file, self.sights
        self.sights = [x for x in sights if not after(x["first"], clock)]
        result = self.result if self.result and after(self.result["time"], clock) else None
        if result: self.result = None
        if any(old):
            self.plays, self.unread, self.removed = old
            self.save()
            file = None
        self.fresh(*new)
        self.result = result
        self.sights = [x for x in sights if after(x["last"], clock)]
        self.file = file if any(new) else None
        self.save()

    def score(self):
        """Compare with the AI's real cards from Gwent's log. None against real players."""
        if not (self.ai and self.begun and self.ended): return None
        real, read = collections.Counter(p["name"] for p in self.ai), collections.Counter(p["name"] for p in self.plays)
        return dict(read=sum((real & read).values()), played=sum(real.values()),
                    missed=sorted((real - read).elements()), extra=sorted((read - real).elements()))

    def save(self):
        if not (self.plays or self.unread or self.removed): return
        try:
            self.folder.mkdir(exist_ok=True)
            if not self.file:
                name, n = datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S"), 1
                self.file = self.folder / f"{name}.json"
                while self.file.exists(): n += 1; self.file = self.folder / f"{name}_{n}.json"
            seen = self.seen()
            data = dict(faction=FACTIONS.get(self.faction(seen)), start=self.begun, end=self.ended,
                        result=self.result and self.result["result"], mine=self.result and self.result["mine"], score=self.score(),
                        played=self.plays, unread=self.unread, removed=self.removed, ai_log=self.ai,
                        leader=self.db.cards[self.led]["name"] if self.led else None, leader_id=self.led,
                        closest=[dict(name=d["name"], url=d["url"], fits=m) for d, m in self.guess(seen)[0][:3]])
            new = self.file.with_suffix(".tmp")
            new.write_text(json.dumps(data, indent=1, ensure_ascii=False)); new.replace(self.file)
        except OSError as x: self.status = f"Problem: could not save the match ({x})"

    # --- the live reader ---
    def toggle(self):
        if self.proc.state() != QProcess.NotRunning:
            self.stopping = True; self.proc.terminate(); return
        self.status = "Pick the Gwent window in the sharing window that opens."
        self.buffer, self.errors, self.stopping, self.hand = b"", b"", False, None
        self.begun = None  # the log is only followed from now on
        self.proc.start(sys.executable, [str(HERE / "watch.py")] + (["--selftest", self.test] if self.test else []))
        self.start.setText("Stop watching"); self.show_all()

    def complaint(self):
        self.errors = (self.errors + bytes(self.proc.readAllStandardError()))[-4000:]

    def stopped(self, code=0, how=QProcess.NormalExit):
        self.start.setText("Start watching"); self.hand = None
        if (code or how != QProcess.NormalExit) and not self.stopping and not self.status.startswith("Problem"):
            last = self.errors.decode(errors="replace").strip().splitlines()
            self.status = "Problem: the reader stopped. " + (last[-1] if last else "")
        if not self.status.startswith("Problem"): self.status = "Stopped."
        self.show_all()

    def incoming(self):
        self.buffer += bytes(self.proc.readAllStandardOutput())
        *lines, self.buffer = self.buffer.split(b"\n")
        for line in lines:
            try: self.event(json.loads(line))
            except ValueError: pass
        self.show_all()

    def event(self, e):
        if not isinstance(e, dict): return super().event(e)  # Qt's own events
        kind = e["type"]
        if kind == "card" and e["id"] not in self.db.cards: kind = "unread"  # the deck list was updated since
        if kind == "status": self.status = e["text"]
        elif kind == "error": self.status = "Problem: " + e["text"]
        elif kind == "hand": self.hand = e["cards"]
        elif kind == "card":
            if self.ended and e["time"] != self.ended and after(e["time"], self.ended): self.next_match()
            self.plays.append(e); self.status = "Watching."; self.save()
        elif kind == "unread":
            if self.ended and e["time"] != self.ended and after(e["time"], self.ended): self.next_match()
            self.unread.append(e); self.save()
        elif kind == "leader": self.see_leader(e["id"], e["time"])
        elif kind == "result":
            self.result = dict(result=e["result"], mine=IN_LOG.get(e["mine"], e["mine"]), time=e["time"]); self.save()
        elif kind == "ai": self.ai.append(e)  # never shown during the match
        elif kind == "start":  # comes late from the log: drop only cards from before this match
            self.split(e["time"])
            self.begun = e["time"]
        elif kind == "end":
            late = [p for p in self.plays if p["time"] != e["time"] and after(p["time"], e["time"])]
            self.ended = e["time"]
            if late or any(x["last"] != e["time"] and after(x["last"], e["time"]) for x in self.sights): self.split(e["time"])  # the next match had already begun
            else:
                self.save()
                s = self.score()
                won = f" You {WORD[self.result['result']].lower()}." if self.result and self.result["result"] in WORD else ""
                self.status = ("Match ended and saved." if self.file else "Match ended.") + won
                if s: self.status += f" Read {s['read']} of the AI's {s['played']} cards."

    # --- buttons ---
    def clear(self):
        self.fresh()
        self.show_all()

    def next_match(self):
        """The first card after a match ended. A leader picked since then belongs to the new match."""
        sights = [x for x in self.sights if x["last"] != self.ended and after(x["last"], self.ended)]
        self.fresh()
        self.sights = sights

    def see_leader(self, i, time):
        if i not in self.db.cards: return
        if self.ended and time != self.ended and after(time, self.ended): self.next_match()  # the next opponent is here
        last = self.sights[-1] if self.sights else None
        if last and last["hand"]: return  # your own pick wins
        if last and last["id"] == i: last["last"] = time
        else: self.sights.append(dict(id=i, first=time, last=time, hand=False)); self.save()

    def open_leaders(self):
        self.leaders.popup(self.header.mapToGlobal(self.header.rect().bottomLeft()))

    def open_more(self):
        left, down = (self.more.width() - self.menu.sizeHint().width()) // 2, self.more.height() + 4  # centred under the button
        self.menu.popup(self.more.mapToGlobal(look.QPointF(left, down)).toPoint())

    def open_add(self):
        self.add.setVisible(self.add.isHidden()); self.adding.setText("+ Add card" if self.add.isHidden() else "Close")
        self.add.setFocus()

    def pick_leader(self, i):
        """Your own pick wins over what the tracker sees. None gives the choice back to it."""
        if self.ended and i: self.next_match()
        self.sights = [x for x in self.sights if not x["hand"]] + ([dict(id=i, first=now(), last=now(), hand=True)] if i else [])
        self.save()
        self.show_all()

    def add_card(self):
        i = self.by_name.get(self.add.text().strip().lower())
        if not i: self.status = f"No card is called “{self.add.text().strip()}”. Pick one from the list."
        else:
            self.plays.append(dict(type="card", name=self.db.cards[i]["name"], id=i, time=self.ended or now(), hand="added"))
            # the completer writes the name again after Enter, so empty the box a moment later
            self.status = f"Added {self.db.cards[i]['name']}."; QTimer.singleShot(0, self.add.clear)
            self.save()
        self.show_all()

    def download(self):
        self.renew.setEnabled(False); self.status = "Getting the newest deck list…"; self.show_all()
        ask = QNetworkRequest(QUrl(NEWEST)); ask.setTransferTimeout(30000)
        reply = self.net.get(ask)
        reply.finished.connect(lambda: self.downloaded(reply))

    def downloaded(self, reply):
        self.renew.setEnabled(True); reply.deleteLater()
        if reply.error() != QNetworkReply.NoError: self.status = f"Could not get new decks ({reply.errorString()}). The old list still works."
        else: self.new_decks(bytes(reply.readAll()))
        self.show_all()

    def new_decks(self, data):
        """Use a new deck list only when it is complete. The old file is kept as decks.previous.json."""
        path, new = HERE / "decks.json", HERE / "decks.new.json"
        try:
            new.write_bytes(data)
            db = Decks(new)
            used = {p["id"] for p in self.plays + self.removed} | ({self.led} if self.led else set())
            whole = all(c.get("rarity") in RARITY and "provisions" in c for c in db.cards.values() if c["type"] != "leader")
            if len(db.decks) < len(self.db.decks) / 2 or not used <= set(db.cards) or not whole:
                raise ValueError("it looks incomplete")
            if db.scraped <= self.db.scraped:
                self.status = f"You already have the newest decks ({self.db.scraped})."; new.unlink(); return
            shutil.copy2(path, HERE / "decks.previous.json"); new.replace(path)
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as x:
            new.unlink(missing_ok=True)
            self.status = f"Kept the old deck list, the new one could not be used ({x!r})."; return
        more = len(db.decks) - len(self.db.decks)
        self.db = db; self.fill_choices()
        self.status = f"Decks updated to {db.scraped} ({len(db.decks)} decks, {more:+d})."
        if self.proc.state() != QProcess.NotRunning: self.status += " New card names are read after you stop and start watching."

    def remove_card(self, play=None):
        for p in [play] if play else [i.data(0, Qt.UserRole) for i in self.played.selectedItems()]:
            self.plays.remove(p); self.removed.append(p); self.status = f"Removed {p['name']}."
        self.save()
        self.show_all()

    def show_history(self):
        self.history = History(self.folder, self.db.cards)
        self.history.show()

    def open_search(self):
        fac, ids = self.faction(self.seen()), sorted(self.seen())
        QDesktopServices.openUrl(QUrl(SITE + "#" + urllib.parse.urlencode({**({"f": fac} if fac else {}), "c": ",".join(ids)}, safe=",")))

    # --- drawing ---
    def seen(self):
        return collections.Counter(p["id"] for p in self.plays)

    def guess(self, seen):
        return self.db.guess(seen, self.led)

    def faction(self, seen):
        return self.db.faction(seen) or (self.db.cards[self.led]["faction"] if self.led else None)

    def odd(self, i, fac, copies):
        """Cannot come from the opponent's own deck: another faction, or too many copies."""
        c = self.db.cards[i]
        return c["faction"] not in ("NE", fac) and c.get("secondaryFaction") != fac or \
            copies > (1 if c["rarity"] in ("legendary", "epic") else 2)

    def show_all(self):
        seen, cards = self.seen(), self.db.cards
        found, chance = self.guess(seen)
        total, fac = sum(seen.values()), self.faction(seen)
        known = lambda x: "–" if x is None else x
        under = cards[self.led]["name"] + (" · your pick" if self.sights[-1]["hand"] else "") if self.led else \
            "Leader not seen yet" if fac or self.watching() else "Start watching, then pick the Gwent window"
        self.header.show_opponent(FACTIONS[fac] if fac else "Waiting for opponent" if self.watching() else "No match yet", under,
                                  look.FACTION.get(fac), self.led, ((known(self.hand), "in hand"), (max(0, DECK - total) if fac else "–", "cards left")))
        n = len(self.unread)
        self.note.setText(self.status + (f" {n} card{'s' if n > 1 else ''} could not be read." if n else ""))
        self.light.set(look.RED if self.status.startswith("Problem") else look.FAINT if not self.watching() else
                       look.GREEN if self.hand is not None else look.GOLD)
        if self.start.property("busy") != self.watching():  # gold only while it is the next thing to press
            self.start.setProperty("busy", self.watching()); self.start.style().polish(self.start)
        self.played_count.setText(str(total) if total else "")

        picked = [i.data(0, Qt.UserRole) for i in self.played.selectedItems()]  # a new card must not undo the selection
        self.played.fill([(p["name"], {Qt.UserRole: p, NUMBER: cards[p["id"]]["provisions"], COLOUR: RARITY[cards[p["id"]]["rarity"]],
                                       NOTE: "created?" if self.odd(p["id"], fac, seen[p["id"]]) else None}) for p in reversed(self.plays)],
                         new=total > self.shown)
        self.shown = total
        for n in range(self.played.topLevelItemCount()):
            i = self.played.topLevelItem(n)
            if i.data(0, Qt.UserRole) in picked: i.setSelected(True)

        rows = []
        for (i, k), v in sorted(chance.items(), key=lambda x: -x[1])[:DECK]:
            if v < 0.08: break
            c = cards[i]
            both = not k and chance.get((i, 1), 0) > v - 0.1  # about as sure of two copies: one line is enough
            if k and chance.get((i, 0), 0) - 0.1 < v and (i, 0) in chance: continue
            rows.append((c["name"] + (" ×2" if both else " (2nd copy)" if k else ""), {NUMBER: c["provisions"], COLOUR: RARITY[c["rarity"]], CHANCE: v}))
        self.left.fill(rows)

        rows, lists = [], set()
        for d, m in found:
            key = frozenset(d["cards"].items())
            if key in lists: continue
            lists.add(key)
            rows.append((d["name"], {Qt.UserRole: d["url"], PICTURE: d["leader"], SECOND: cards[d["leader"]]["name"], RIGHT: f"{m} of {total}" if total else "",
                                     Qt.ToolTipRole: f"Open {d['name']}\nUpdated {d['updated'] or 'long ago'}"}))
            if len(lists) == 8: break
        self.decks.fill(rows)
        self.search.setEnabled(bool(seen))

    def watching(self):
        return self.proc.state() != QProcess.NotRunning

    def closeEvent(self, e):
        if not self.test and not self.isMaximized(): self.settings.setValue("size", self.size())
        if getattr(self, "history", None): self.history.close()
        self.proc.finished.disconnect()
        self.proc.terminate()
        if not self.proc.waitForFinished(2000): self.proc.kill(); self.proc.waitForFinished(1000)
        super().closeEvent(e)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setDesktopFileName(look.APP)  # Wayland finds the window's icon and name through the start menu entry
    app.setWindowIcon(QIcon(str(look.ICON)))
    w = Tracker(sys.argv[2] if sys.argv[1:2] == ["--selftest"] else None)
    w.show()
    sys.exit(app.exec())
