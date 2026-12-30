#!/usr/bin/env python3
"""Watch the Gwent window and print one JSON line per card the opponent plays. Saves no pictures.
Started by tracker.py.  --selftest FOLDER plays recorded pictures instead of sharing the screen."""
import datetime, json, pathlib, queue, re, sys, threading, time
import numpy as np
from PIL import Image
import record
from record import GLib, Gst, Recorder
from leader import Leaders
from readname import PANEL, Names
from trigger import CLOCK, LOGS

HERE = pathlib.Path(__file__).resolve().parent
AI_CARD = re.compile(r"\[AIPCP\] Playing card: \[T:(.*), ID:(\d+), CardId:")  # only in matches against the AI
RESULT = re.compile(r"DecisionPoint=matchEnded, parameters\[faction\]=(\w+), parameters\[result\]=(\w+)")  # real matches
TRY_FOR = 2.5  # seconds to keep trying to read a name


def say(**k):
    print(json.dumps(k), flush=True)


class Watcher(Recorder):
    def __init__(self, logs=LOGS):
        super().__init__(HERE, logs)
        self.names, self.work, self.reading = Names(HERE / "decks.json"), queue.Queue(), None
        self.last, self.last_at = (None, True), 0.0
        self.hand, self.size = None, None
        self.leaders, self.icons, self.look_at, self.maybe = Leaders(), queue.Queue(1), 0.0, None
        threading.Thread(target=self.leader, daemon=True).start()
        threading.Thread(target=self.reader, daemon=True).start()

    def seen(self, img):  # called for every look, about 4 times a second
        now = time.monotonic()
        if img.shape != self.size:
            self.size, (h, w) = img.shape, img.shape[:2]
            if abs(w / h - 16 / 9) > 0.02:
                say(type="status", text=f"The shared window is {w}x{h}. Cards can only be read in a 16:9 picture, such as 1920x1080.")
        jobs = self.counter.see(now, img)
        if self.counter.value != self.hand:
            self.hand = self.counter.value
            say(type="hand", cards=self.hand)
        if now >= self.look_at and self.counter.maybe is not None and self.icons.empty():  # the board is in view
            self.look_at = now + 1
            self.icons.put((self.leaders.cut(img), datetime.datetime.now().strftime("%H:%M:%S")))
        if self.counter.rose:
            self.counter.rose = False
            self.reading = dict(until=now + TRY_FOR, done=False, why="new", sure=False, clock=datetime.datetime.now().strftime("%H:%M:%S"))
        for why in jobs:
            if why.endswith("-shown"):
                self.reading = dict(until=now + TRY_FOR, done=False, why=why.split("-")[0], sure=True, clock=datetime.datetime.now().strftime("%H:%M:%S"))
        r = self.reading
        if r and not r["done"]:
            k = img.shape[1] / 2560
            y0, y1 = round((PANEL[1] - 4) * k), round((PANEL[3] + 4) * k)
            band = np.zeros((img.shape[0], img.shape[1], 3), np.uint8)  # only the name line is kept
            band[y0:y1] = img[y0:y1]
            last = now >= r["until"]
            self.work.put((r, Image.fromarray(band), last))
            if last:
                self.reading = None

    def leader(self):
        while True:
            icon, clock = self.icons.get()
            found = self.leaders.read(icon)
            if found and found == self.maybe:  # the same one twice in a row
                say(type="leader", id=found, time=clock)
                self.look_at = time.monotonic() + 3
            self.maybe = found

    def reader(self):
        while True:
            r, img, last = self.work.get()
            if r["done"]:
                continue
            try:
                card, text = self.names.read(img)
            except Exception as x:  # without this the reader would die and no card would ever show up
                GLib.idle_add(self.stop, f"Could not read card names ({x})")
                return
            if card:
                r["done"] = True
                again = self.last == (card[1], r["sure"]) or not r["sure"] and self.last[0] == card[1]
                if again and time.monotonic() - self.last_at < 3:
                    continue  # the same panel is still open
                self.last, self.last_at = (card[1], r["sure"]), time.monotonic()
                say(type="card", name=card[0], id=card[1], time=r["clock"], hand=r["why"])
            elif last:
                r["done"] = True
                if r["sure"]:
                    say(type="unread", text=text, time=r["clock"], hand=r["why"])

    def watch(self):
        for line in self.tail.lines():
            what = self.trigger.feed(line)
            if what in ("start", "end"):  # the log is late, so its own clock time is passed on
                say(type=what, time=CLOCK.match(line)[0][:8])
            result = RESULT.search(line)
            if result and CLOCK.match(line):
                say(type="result", mine=result[1], result=result[2], time=CLOCK.match(line)[0][:8])
            ai = AI_CARD.search(line)
            if ai and CLOCK.match(line):
                say(type="ai", name=ai[1], id=ai[2], time=CLOCK.match(line)[0][:8])
        return True

    def open(self):
        pass

    def close(self):
        pass

    def say(self, text):
        say(type="status", text=text.replace(" It stops by itself at the end.", ""))

    def report(self):
        return True

    def stop(self, why=None):
        if self.pipe:
            self.watch()  # the match may have ended just now
        if why:
            say(type="error", text=why)
        return super().stop(None)


if __name__ == "__main__":
    Gst.init(None)
    test = sys.argv[2] if sys.argv[1:2] == ["--selftest"] else None
    if test:
        record.SELFTEST = test
    w = Watcher("/nonexistent" if test else LOGS)
    sys.exit(w.run(bool(test)))
