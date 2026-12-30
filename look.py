"""How the app looks: colours, fonts, rows and the small painted parts. No logic."""
import functools, pathlib
from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QAbstractItemView, QHBoxLayout, QLabel, QPushButton, QStyle, QStyledItemDelegate, QTreeWidget, QTreeWidgetItem, QWidget

HERE = pathlib.Path(__file__).resolve().parent
ICON = next(f for f in (HERE / "my-icon.png", HERE / "icon.svg") if f.exists() or f.suffix == ".svg")  # your own icon, else the standard one
APP = "gwent-deck-tracker"  # the name of the start menu entry; the desktop finds the window's icon by it
BACK, CARD, HOVER, LINE = "#14161a", "#20242b", "#2c323c", "#3a414d"  # window, boxes on it, pointed at, borders
TEXT, SOFT, FAINT = "#eceef1", "#9aa1ac", "#646b77"
GOLD, GREEN, RED = "#e0ab57", "#6fcf97", "#eb7070"
RARITY = {"legendary": "#e8b04a", "epic": "#bd8bea", "rare": "#64a8ec", "common": "#c3c9d2"}
FACTION = {"MO": "#e06666", "NG": "#a3a8b0", "NR": "#4a86e8", "ST": "#34a853", "SK": "#8e7cc3", "SY": "#e69138"}
SIDE = 14  # empty space left and right of the boxes
NUMBER, COLOUR, CHANCE, NOTE, SECOND, PICTURE, RIGHT = (Qt.UserRole + n for n in range(1, 8))

STYLE = f"""
QWidget {{ background: {BACK}; color: {TEXT}; font-family: "Inter", "Adwaita Sans", "Noto Sans", sans-serif; font-size: 14px; }}
QLabel {{ background: transparent; }}
QWidget#window {{ background: transparent; }}
QLabel#bar {{ color: {SOFT}; font-size: 13px; font-weight: 550; }}
QLabel#head {{ font-size: 13px; font-weight: 600; }}
QLabel#count, QLabel#note {{ color: {SOFT}; font-size: 13px; }}
QLabel#title {{ font-size: 20px; font-weight: 650; }}
QTreeWidget {{ background: {CARD}; border: 1px solid {LINE}; border-radius: 10px; padding: 4px; outline: 0; }}
QTreeWidget#loose {{ background: transparent; border: 0; padding: 0; }}
QPushButton {{ background: {CARD}; border: 1px solid {LINE}; border-radius: 10px; padding: 10px 16px; font-weight: 550; }}
QPushButton:hover {{ background: {HOVER}; }} QPushButton:pressed {{ background: {LINE}; }}
QPushButton:focus {{ border-color: {GOLD}; }}
QPushButton#main {{ background: {GOLD}; border-color: {GOLD}; color: #1c1608; font-weight: 650; }}
QPushButton#main:hover {{ background: #edbd70; }} QPushButton#main:pressed {{ background: #c9964a; }}
QPushButton#main:focus {{ border-color: {TEXT}; }}
QPushButton#main[busy="true"] {{ background: {CARD}; border-color: {LINE}; color: {TEXT}; }}
QPushButton#main[busy="true"]:hover {{ background: {HOVER}; }}
QPushButton#quiet {{ background: {CARD}; border: 1px solid {LINE}; color: {TEXT}; padding: 4px 11px; border-radius: 7px; font-size: 13px; }}
QPushButton#quiet:hover {{ background: {HOVER}; color: {TEXT}; }} QPushButton#quiet:focus {{ border-color: {GOLD}; }}
QPushButton#quiet::menu-indicator {{ image: none; width: 0; }}
QLineEdit {{ background: {CARD}; border: 1px solid {LINE}; border-radius: 9px; padding: 7px 11px; selection-background-color: {GOLD}; selection-color: #1c1608; }}
QLineEdit:focus {{ border-color: {GOLD}; }}
QMenu {{ background: {CARD}; border: 1px solid {LINE}; padding: 6px; }}
QMenu::item {{ background: transparent; padding: 7px 22px 7px 10px; border-radius: 6px; }}
QMenu::item:selected {{ background: {HOVER}; }} QMenu::item:disabled {{ color: {FAINT}; }}
QMenu {{ icon-size: 22px; }} QMenu::icon {{ padding-left: 8px; }} QMenu::separator {{ height: 1px; background: {LINE}; margin: 6px 8px; }}
QListView {{ background: {CARD}; border: 1px solid {LINE}; padding: 4px; outline: 0; }}
QListView::item {{ padding: 6px 8px; border-radius: 5px; }} QListView::item:selected {{ background: {HOVER}; color: {TEXT}; }}
QScrollBar:vertical {{ background: transparent; width: 8px; margin: 0; }}
QTreeWidget QScrollBar:vertical {{ background: {CARD}; }} QTreeWidget#loose QScrollBar:vertical {{ background: {BACK}; }}
QScrollBar::handle:vertical {{ background: {LINE}; border-radius: 3px; min-height: 28px; margin: 0 1px; }}
QScrollBar::handle:vertical:hover {{ background: {FAINT}; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ height: 0; background: transparent; }}
QToolTip {{ background: {HOVER}; color: {TEXT}; border: 1px solid {LINE}; padding: 5px 8px; }}
"""


def clear(colour, share):
    c = QColor(colour); c.setAlphaF(share); return c


@functools.lru_cache(None)
def leader_picture(i):
    return QPixmap(str(HERE / "leaders" / f"{i}.png"))


@functools.lru_cache(None)
def dot(colour):
    p = QPixmap(32, 32); p.fill(Qt.transparent)
    q = QPainter(p); q.setRenderHint(QPainter.Antialiasing); q.setBrush(QColor(colour)); q.setPen(Qt.NoPen); q.drawEllipse(7, 7, 18, 18); q.end()
    return QIcon(p)


def write(p, box, text, size=14, weight=QFont.Normal, colour=TEXT, align=Qt.AlignLeft | Qt.AlignVCenter):
    """Draw one line of text, shortened with … when it does not fit. Returns its width."""
    f = QFont(p.font()); f.setPixelSize(size); f.setWeight(QFont.Weight(weight)); p.setFont(f); p.setPen(QColor(colour))
    text = p.fontMetrics().elidedText(text, Qt.ElideRight, int(box.width()) + 1)
    p.drawText(box, align | Qt.TextSingleLine, text)
    return p.fontMetrics().horizontalAdvance(text)


class Tool(QPushButton):
    """A small window button: "min", "max" or "close"."""
    def __init__(self, kind, clicked):
        super().__init__(clicked=clicked); self.kind = kind
        self.setFixedSize(28, 28); self.setFocusPolicy(Qt.NoFocus); self.setAccessibleName({"min": "Minimize", "max": "Maximize", "close": "Close"}[kind])

    def paintEvent(self, e):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing); p.setPen(Qt.NoPen); over = self.underMouse()
        if over: p.setBrush(QColor(RED if self.kind == "close" else HOVER)); p.drawRoundedRect(self.rect(), 7, 7)
        p.setPen(QPen(QColor(BACK if over and self.kind == "close" else TEXT if over else SOFT), 1.5, Qt.SolidLine, Qt.RoundCap))
        m = QPointF(14, 14)
        if self.kind == "min": p.drawLine(m + QPointF(-4.5, 0), m + QPointF(4.5, 0))
        elif self.kind == "max": p.setBrush(Qt.NoBrush); p.drawRoundedRect(QRectF(9.5, 9.5, 9, 9), 2, 2)
        else: p.drawLine(m + QPointF(-4, -4), m + QPointF(4, 4)); p.drawLine(m + QPointF(-4, 4), m + QPointF(4, -4))


class Grip(QWidget):
    """An invisible strip along the window's edge to resize it with."""
    def __init__(self, window, edges):
        super().__init__(window); self.edges = edges
        flat = {Qt.LeftEdge: Qt.SizeHorCursor, Qt.RightEdge: Qt.SizeHorCursor, Qt.TopEdge: Qt.SizeVerCursor, Qt.BottomEdge: Qt.SizeVerCursor}
        self.setCursor(flat.get(edges) or (Qt.SizeFDiagCursor if edges in (Qt.TopEdge | Qt.LeftEdge, Qt.BottomEdge | Qt.RightEdge) else Qt.SizeBDiagCursor))

    def place(self, w, h):
        e, thin, corner = self.edges, 4, 12
        side, level = e & (Qt.LeftEdge | Qt.RightEdge), e & (Qt.TopEdge | Qt.BottomEdge)
        wide, high = (corner, corner) if side and level else (thin, h) if side else (w, thin)
        self.setGeometry(w - wide if e & Qt.RightEdge else 0, h - high if e & Qt.BottomEdge else 0, wide, high)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton: self.window().windowHandle().startSystemResize(self.edges)


class Window(QWidget):
    """A window that draws its own title bar, so bar and content are one piece. Drag any empty spot to move it."""
    def __init__(self, title):
        super().__init__(None, Qt.Window | Qt.FramelessWindowHint, objectName="window")
        self.setAttribute(Qt.WA_TranslucentBackground); self.setWindowTitle(title); self.setStyleSheet(STYLE)
        L, R, T, B = Qt.LeftEdge, Qt.RightEdge, Qt.TopEdge, Qt.BottomEdge
        self.grips = [Grip(self, e) for e in (L, R, T, B, T | L, T | R, B | L, B | R)]

    def bar(self, *extra):
        """The title bar: icon, name, then extra buttons, minimize, maximize and close."""
        icon = QLabel(); icon.setPixmap(QIcon(str(ICON)).pixmap(QSize(20, 20), self.devicePixelRatio()))
        row = line(icon, QLabel(self.windowTitle(), objectName="bar"), None, *extra, Tool("min", self.showMinimized), Tool("max", self.swap_size), Tool("close", self.close))
        row.setContentsMargins(4, 0, 0, 4); row.setSpacing(6)
        return row

    def swap_size(self):
        self.showNormal() if self.isMaximized() else self.showMaximized()

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.LeftButton and e.position().y() < 42: self.swap_size()

    def resizeEvent(self, e):
        for g in self.grips: g.place(self.width(), self.height()); g.raise_(); g.setVisible(not self.isMaximized())
        super().resizeEvent(e)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and self.windowHandle(): self.windowHandle().startSystemMove()

    def paintEvent(self, e):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        round_ = 0 if self.isMaximized() or self.isFullScreen() else 11
        p.setBrush(QColor(BACK)); p.setPen(QPen(QColor(LINE), 1)); p.drawRoundedRect(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), round_, round_)


class Row(QStyledItemDelegate):
    """One line: number badge or picture, name, and on the right a chance, a text or a remove cross."""
    def sizeHint(self, option, index):
        loose = option.widget.loose
        if loose and index.parent().isValid(): return QSize(100, 32 + 10 * self.last(index))
        return QSize(100, 60 if loose else 48 if index.data(SECOND) else 33)

    @staticmethod
    def last(index):
        return index.row() == index.model().rowCount(index.parent()) - 1

    def box(self, p, option, index):
        """In a loose list every entry is its own box, and an open one holds its lines."""
        view = option.widget
        r = QRectF(option.rect).adjusted(.5, .5, -.5 - 4 * (view.verticalScrollBar().maximum() > 0), -.5)
        child, more = index.parent().isValid(), view.isExpanded(index)
        end = not more and (not child or self.last(index))
        if end: r.setBottom(r.bottom() - 8)
        p.save(); p.setClipRect(option.rect)  # what sticks out is cut off, so the parts join into one box
        p.setPen(QPen(QColor(LINE), 1)); p.setBrush(QColor(BACK if child else HOVER if option.state & QStyle.State_MouseOver else CARD))
        p.drawRoundedRect(r.adjusted(0, -20 if child else 0, 0, 0 if end else 20), 10, 10)
        if more: p.drawLine(QPointF(r.left(), option.rect.bottom() + .5), QPointF(r.right(), option.rect.bottom() + .5))
        p.restore()
        return r

    def paint(self, p, option, index):
        p.save(); p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        view, box = option.widget, QRectF(option.rect).adjusted(0, 1, -2, -1)
        if view.loose: box = self.box(p, option, index)
        hover, chosen = option.state & QStyle.State_MouseOver, option.state & QStyle.State_Selected
        p.setPen(Qt.NoPen)
        if (hover or chosen) and not view.loose: p.setBrush(QColor(HOVER)); p.drawRoundedRect(box, 8, 8)
        if view.glow and index.row() == 0 and not index.parent().isValid():
            p.setBrush(clear(GOLD, 0.28 * view.glow)); p.drawRoundedRect(box, 8, 8)
        side = 12 if view.loose else 8
        x, right = box.left() + side, box.right() - side
        if not self.last(index) and (index.parent().isValid() or not view.loose):
            p.setPen(QPen(clear(LINE, .55), 1)); y = option.rect.bottom() + .5; p.drawLine(QPointF(x, y), QPointF(right, y)); p.setPen(Qt.NoPen)
        if view.loose and index.model().hasChildren(index):  # an arrow: this opens
            m, d = QPointF(right - 5, box.center().y()), -1 if view.isExpanded(index) else 1
            p.setPen(QPen(QColor(SOFT), 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)); p.setBrush(Qt.NoBrush)
            p.drawPolyline([m + QPointF(-4, -2 * d), m + QPointF(0, 2 * d), m + QPointF(4, -2 * d)]); right -= 22

        picture, number = index.data(PICTURE), index.data(NUMBER)
        if picture and not leader_picture(picture).isNull():
            p.drawPixmap(QRectF(x, box.center().y() - 15, 30, 30), leader_picture(picture), QRectF(leader_picture(picture).rect())); x += 42
        elif number is not None:
            colour, badge = index.data(COLOUR), QRectF(x, box.center().y() - 10, 28, 20)
            p.setBrush(clear(colour, 0.16)); p.setPen(Qt.NoPen); p.drawRoundedRect(badge, 6, 6)
            write(p, badge, str(number), 12, 650, colour, Qt.AlignCenter); x += 40

        chance, text = index.data(CHANCE), index.data(RIGHT)
        if chance is not None:
            write(p, QRectF(right - 40, box.top(), 40, box.height()), f"{min(99, round(chance * 100))}%", 13, 550,
                  TEXT if chance >= .4 else SOFT, Qt.AlignRight | Qt.AlignVCenter)
            bar = QRectF(right - 96, box.center().y() - 2, 48, 4); p.setPen(Qt.NoPen)
            p.setBrush(QColor(LINE)); p.drawRoundedRect(bar, 2, 2)
            bar.setWidth(max(4, bar.width() * min(1, chance))); p.setBrush(clear(GOLD, 0.45 + 0.55 * min(1, chance))); p.drawRoundedRect(bar, 2, 2)
            right -= 108
        elif view.removable and hover:
            m = QPointF(right - 5, box.center().y()); p.setPen(QPen(QColor(TEXT), 1.6, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(m + QPointF(-4, -4), m + QPointF(4, 4)); p.drawLine(m + QPointF(-4, 4), m + QPointF(4, -4)); right -= 26
        elif text:
            right -= write(p, QRectF(right - 130, box.top(), 130, box.height()), text, 13, 550, index.data(COLOUR) if number is None and index.data(COLOUR) else SOFT, Qt.AlignRight | Qt.AlignVCenter) + 12
        note = index.data(NOTE)
        if note: right -= write(p, QRectF(right - 130, box.top(), 130, box.height()), note, 12, 450, SOFT, Qt.AlignRight | Qt.AlignVCenter) + 12

        second = index.data(SECOND)
        if second:
            y = box.center().y()
            write(p, QRectF(x, y - 19, right - x, 19), index.data(), 14, 550)
            write(p, QRectF(x, y + 1, right - x, 17), second, 12, 400, SOFT)
        else: write(p, QRectF(x, box.top(), right - x, box.height()), index.data(), 14, 500, index.data(COLOUR) or TEXT)
        p.restore()


def line(*widgets):
    """Widgets next to each other; None is empty space."""
    row = QHBoxLayout(); row.setSpacing(8); row.setContentsMargins(0, 0, 0, 0)
    for x in widgets: row.addStretch(1) if x is None else row.addWidget(x)
    return row


class Rows(QTreeWidget):
    """A list that redraws only when something changed and keeps its place."""
    remove = Signal(object)

    def __init__(self, empty="", removable=False, hand=False, loose=False):
        super().__init__(columnCount=1, headerHidden=True, rootIsDecorated=False, indentation=0, mouseTracking=True)
        self.loose = loose  # separate boxes instead of lines in one box
        if loose: self.setObjectName("loose")
        self.empty, self.removable, self.glow, self.rows = empty, removable, 0.0, None
        self.setItemDelegate(Row(self)); self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff); self.setMinimumHeight(76)
        if hand: self.viewport().setCursor(Qt.PointingHandCursor)
        self.fade = QVariantAnimation(self, startValue=1.0, endValue=0.0, duration=1600)
        self.fade.valueChanged.connect(self.shine)

    def shine(self, v):
        self.glow = v; self.viewport().update()

    def fill(self, rows, new=False):
        """rows: [(name, {role: value})]"""
        if rows == self.rows: return
        place, self.rows = self.verticalScrollBar().value(), rows
        self.clear()
        for name, data in rows:
            i = QTreeWidgetItem([name])
            for role, value in data.items():
                if role == Qt.ToolTipRole: i.setToolTip(0, value)
                else: i.setData(0, role, value)
            self.addTopLevelItem(i)
        self.verticalScrollBar().setValue(0 if new else place)
        if new: self.fade.stop(); self.fade.start()

    def mouseReleaseEvent(self, e):
        i = self.itemAt(e.position().toPoint())
        if self.removable and i and e.button() == Qt.LeftButton and e.position().x() > self.visualItemRect(i).right() - 36:
            self.remove.emit(i.data(0, Qt.UserRole)); return
        super().mouseReleaseEvent(e)

    def paintEvent(self, e):
        super().paintEvent(e)
        p, area, bar = QPainter(self.viewport()), self.viewport().rect(), self.verticalScrollBar()
        for more, edge, inside in ((bar.value() > 0, 0, 26), (bar.value() < bar.maximum(), area.height(), area.height() - 26)):
            if more:  # the list goes on: fade out instead of cutting a row in half
                g = QLinearGradient(0, edge, 0, inside); under = BACK if self.loose else CARD; g.setColorAt(0, QColor(under)); g.setColorAt(1, clear(under, 0))
                p.fillRect(0, min(edge, inside), area.width(), 26, g)
        if self.topLevelItemCount() or not self.empty: return
        f = p.font(); f.setPixelSize(13); p.setFont(f); p.setPen(QColor(SOFT))
        p.drawText(self.viewport().rect().adjusted(24, 0, -24, 0), Qt.AlignCenter | Qt.TextWordWrap, self.empty)


class Header(QWidget):
    """The opponent: leader, faction and the numbers, tinted in the faction's colour. Click it to choose the leader."""
    clicked = Signal()

    def __init__(self):
        super().__init__(toolTip="Click to choose the opponent's leader yourself")
        self.setFixedHeight(148); self.setCursor(Qt.PointingHandCursor); self.setFocusPolicy(Qt.TabFocus)
        self.now = None

    def show_opponent(self, *now):
        """title, line under it, colour, leader id, [(number, label), ...]"""
        if now != self.now: self.now = now; self.setAccessibleName(f"{now[0]}, {now[1]}"); self.update()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton: self.clicked.emit()

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Space): self.clicked.emit()
        else: super().keyPressEvent(e)

    def event(self, e):
        if e.type() in (QEvent.Enter, QEvent.Leave, QEvent.FocusIn, QEvent.FocusOut): self.update()
        return super().event(e)

    def paintEvent(self, e):
        if not self.now: return
        title, under, colour, leader, numbers = self.now
        p = QPainter(self); p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        box = QRectF(self.rect()).adjusted(.5, .5, -.5, -.5); shape = QPainterPath(); shape.addRoundedRect(box, 14, 14)
        p.fillPath(shape, QColor(CARD))
        if colour:
            g = QLinearGradient(box.topLeft(), box.bottomRight()); g.setColorAt(0, clear(colour, .30)); g.setColorAt(.75, clear(colour, .03)); p.fillPath(shape, g)
        p.setPen(QPen(QColor(GOLD if self.hasFocus() else FAINT if self.underMouse() else LINE), 1)); p.drawPath(shape)

        picture = QRectF(16, 14, 54, 54)
        if leader and not leader_picture(leader).isNull(): p.drawPixmap(picture, leader_picture(leader), QRectF(leader_picture(leader).rect()))
        else:
            p.setPen(QPen(QColor(FAINT), 1.5, Qt.DashLine)); p.setBrush(Qt.NoBrush); p.drawRoundedRect(picture.adjusted(5, 5, -5, -5), 10, 10)
            write(p, picture, title[:1] if leader else "?", 20, 600, FAINT, Qt.AlignCenter)
        wide = box.width() - 86 - 16
        write(p, QRectF(86, 17, wide, 26), title, 20, 650)
        write(p, QRectF(86, 43, wide, 20), under, 13, 450, SOFT)
        p.setPen(QPen(clear(TEXT, .08), 1)); p.drawLine(QPointF(16, 82), QPointF(box.right() - 16, 82))
        each = (box.width() - 32) / len(numbers)
        for n, (number, label) in enumerate(numbers):
            write(p, QRectF(16 + n * each, 90, each - 8, 28), str(number), 22, 650, TEXT if number != "–" else FAINT)
            write(p, QRectF(16 + n * each, 118, each - 8, 18), label, 12, 450, SOFT)


class Light(QWidget):
    """A small round lamp: grey, gold, green or red."""
    def __init__(self):
        super().__init__(); self.setFixedSize(10, 18); self.colour = FAINT

    def set(self, colour):
        self.colour = colour; self.update()

    def paintEvent(self, e):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing); p.setPen(Qt.NoPen); p.setBrush(QColor(self.colour)); p.drawEllipse(QRectF(1, 5, 8, 8))
