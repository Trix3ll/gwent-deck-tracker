"""The saved matches: a list with the cards of each match, and your record against every faction. Only reads files."""
import collections, datetime, json
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QLabel, QTreeWidgetItem, QVBoxLayout, QWidget
import look

COLOUR = {"Win": look.GREEN, "Lose": look.RED}
WORD = {"Win": "Won", "Lose": "Lost"}


def load(folder):
    """[(file name, match)], newest first. Damaged files are left out."""
    out = []
    for f in sorted(folder.glob("*.json"), reverse=True):
        try:
            m = json.loads(f.read_text(encoding="utf-8"))
            if isinstance(m, dict) and isinstance(m.get("played"), list): out.append((f.stem, m))
        except (OSError, ValueError): pass
    return out


def record(matches, key):
    """{group: (won, lost)}, most played first. Only matches with a known result count."""
    count = collections.defaultdict(collections.Counter)
    for _, m in matches:
        if m.get("result") in WORD and m.get(key): count[m[key]][m["result"]] += 1
    return {k: (c["Win"], c["Lose"]) for k, c in sorted(count.items(), key=lambda x: (-sum(x[1].values()), x[0]))}


class Records(QWidget):
    """Won and lost against every faction, as thin bars."""
    def __init__(self, rows):
        super().__init__(); self.rows = rows; self.setFixedHeight(len(rows) * 28 + 12)

    def paintEvent(self, e):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(look.LINE), 1)); p.setBrush(QColor(look.CARD)); p.drawRoundedRect(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), 10, 10)
        for n, (name, (won, lost)) in enumerate(self.rows.items()):
            y, bar = 6 + n * 28, QRectF(140, n * 28 + 17.5, self.width() - 212, 5)
            if n: p.setPen(QPen(look.clear(look.LINE, .55), 1)); p.drawLine(QPointF(12, y + .5), QPointF(self.width() - 12, y + .5))
            look.write(p, QRectF(12, y, 126, 28), name, 13, 500)
            p.setPen(Qt.NoPen); p.setBrush(QColor(look.LINE)); p.drawRoundedRect(bar, 2.5, 2.5)
            bar.setWidth(bar.width() * won / (won + lost)); p.setBrush(QColor(look.GOLD))
            if won: p.drawRoundedRect(bar, 2.5, 2.5)
            look.write(p, QRectF(self.width() - 72, y, 60, 28), f"{won} – {lost}", 13, 550, look.SOFT, Qt.AlignRight | Qt.AlignVCenter)


class History(look.Window):
    def __init__(self, folder, cards):
        super().__init__("Match history")
        self.resize(400, 720); self.setMinimumSize(340, 480)
        matches = load(folder)
        won, lost = (sum(m.get("result") == r for _, m in matches) for r in ("Win", "Lose"))
        self.title = QLabel(f"{round(100 * won / (won + lost))}% won" if won + lost else "No results yet", objectName="title")
        self.summary = QLabel(f"{len(matches)} match{'' if len(matches) == 1 else 'es'}, {won} won, {lost} lost" if won + lost else
                              "Win or loss is saved in matches against real players.", objectName="note", wordWrap=True)
        box = QVBoxLayout(self); box.setContentsMargins(look.SIDE, 8, look.SIDE, 14); box.setSpacing(6)
        box.addLayout(self.bar()); box.addLayout(look.line(self.title)); box.addLayout(look.line(self.summary))
        for key, name in (("faction", "Against"), ("mine", "Playing as")):
            r = record(matches, key)
            if r: box.addSpacing(8); box.addLayout(look.line(QLabel(name, objectName="head"))); box.addWidget(Records(r))
        self.list = look.Rows("No matches saved yet. They are added by themselves as you play.", hand=True, loose=True)
        self.list.itemClicked.connect(lambda i: i.setExpanded(not i.isExpanded()))
        self.list.fill([self.row(name, m) for name, m in matches])
        for n, (_, m) in enumerate(matches):
            for p in m["played"]:
                i, c = QTreeWidgetItem([p.get("name", "?")]), cards.get(p.get("id"))
                i.setData(0, look.RIGHT, p.get("time", "")[:5]); self.list.topLevelItem(n).addChild(i)
                if c: i.setData(0, look.NUMBER, c["provisions"]); i.setData(0, look.COLOUR, look.RARITY[c["rarity"]])
        box.addSpacing(8); box.addLayout(look.line(QLabel("Matches", objectName="head"))); box.addWidget(self.list, 1)

    @staticmethod
    def row(name, m):
        try: when = datetime.datetime.strptime(name[:16], "%Y-%m-%d_%H-%M").strftime("%-d %b %H:%M")
        except ValueError: when = name
        under = [m.get("leader"), when]
        return m.get("faction") or "Unknown opponent", {look.PICTURE: m.get("leader_id"), look.SECOND: " · ".join(x for x in under if x),
                                                        look.RIGHT: WORD.get(m.get("result"), m.get("result")), look.COLOUR: COLOUR.get(m.get("result"))}
