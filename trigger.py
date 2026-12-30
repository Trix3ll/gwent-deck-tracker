"""Decide from Gwent's own log when a picture is worth taking. Reads the log file only."""
import glob, os, pathlib, re

IN_STEAM = "steamapps/compatdata/1284410/pfx/drive_c/users/steamuser/AppData/LocalLow/CDProjektRED/Gwent"
STEAM = [pathlib.Path.home() / p for p in (".local/share/Steam", ".steam/steam", ".var/app/com.valvesoftware.Steam/.local/share/Steam")]


def find_logs(steam=STEAM):
    """Gwent's log folder: GWENT_LOGS if set, else the most recently used one in any Steam library."""
    if os.environ.get("GWENT_LOGS"): return os.environ["GWENT_LOGS"]
    libraries = list(steam)
    for s in steam:
        try: libraries += map(pathlib.Path, re.findall(r'"path"\s+"([^"]+)"', (s / "steamapps/libraryfolders.vdf").read_text(errors="replace")))
        except OSError: pass
    found = [l / IN_STEAM for l in libraries if (l / IN_STEAM).is_dir()]
    return str(max(found, key=lambda f: f.stat().st_mtime, default=libraries[0] / IN_STEAM))


LOGS = find_logs()
CLOCK = re.compile(r"^(\d\d):(\d\d):(\d\d\.\d+)")
EFFECT = re.compile(r"\[VFX CORE DONE\].*VFX Name: \((\w+)")
IGNORE = ("VFX_Surf_Click",)  # clicking on the board, not a card


class Trigger:
    """feed() log lines, get back 'start', 'picture', 'end' or None."""
    def __init__(self, gap=5.0):
        self.gap, self.match, self.last = gap, False, -1e9

    def feed(self, line):
        t = CLOCK.match(line)
        if not t:
            return None
        now = int(t[1]) * 3600 + int(t[2]) * 60 + float(t[3])
        if "[BattleHandler] Game Initialized" in line:
            self.match, self.last = True, -1e9
            return "start"
        if not self.match:
            return None
        if "Starting to unload scene: Gameplay" in line:
            self.match = False
            return "end"
        e = EFFECT.search(line)
        if e and not e[1].startswith(IGNORE) and not 0 <= now - self.last < self.gap:
            self.last = now
            return "picture"
        return None


class Tail:
    """New lines from the newest Gwent log, also after Gwent is restarted."""
    def __init__(self, folder=LOGS):
        self.folder, self.path, self.file, self.part = folder, None, None, ""
        self.switch(at_end=True)

    def switch(self, at_end):
        logs = glob.glob(os.path.join(self.folder, "GwentClient-*.log"))
        new = max(logs, key=os.path.getmtime, default=None)
        if new and new != self.path:
            self.path, self.file, self.part = new, open(new, errors="replace"), ""
            if at_end:
                self.file.seek(0, 2)

    def lines(self):
        out = []
        for _ in range(2):  # finish the old log, then look for a newer one
            if self.file:
                *done, self.part = (self.part + self.file.read()).split("\n")
                out += done
            self.switch(at_end=False)
        return out


if __name__ == "__main__":  # how many pictures would the old matches have given?
    for f in sorted(glob.glob(os.path.join(LOGS, "GwentClient-*.log"))):
        trig, n, first = Trigger(), 0, None
        for line in open(f, errors="replace"):
            r = trig.feed(line)
            if r == "start": n, first = 0, line[:8]
            elif r == "picture": n += 1
            elif r == "end": print(os.path.basename(f), first, "-", line[:8], n, "pictures")
