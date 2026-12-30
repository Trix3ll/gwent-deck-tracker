"""Watch the opponent's hand counter ("8/10", top right) and say when to take a picture.
Works only on pictures of the window. Positions are for a 16:9 picture, scaled from 2560x1440."""
import pathlib
import numpy as np
from PIL import Image

HERE = pathlib.Path(__file__).resolve().parent
TEMPLATES = HERE / "digits.npz"
THEIRS, MINE = (2400, 20, 2540, 90), (2400, 1356, 2540, 1426)
ROWS = (500, 190, 2000, 700)  # the opponent's two rows


def cut(img, box):
    k = img.shape[1] / 2560
    x0, y0, x1, y1 = (round(v * k) for v in box)
    return img[y0:y1, x0:x1]


def ink(img, box=THEIRS):
    """White digits as a small black/white picture, or None when the counter is hidden."""
    g = cut(img, box).min(2)
    g = np.asarray(Image.fromarray(g).resize((140, 70), Image.Resampling.BILINEAR), np.float32)
    if g.max() < 130:
        return None
    m = g > 0.62 * g.max()
    return m if 0.04 < m.mean() < 0.14 else None


def same(a, b, n):
    # Only the first number, not "/10". A full hand's 10 is red, so there only a "/10" further right is white.
    if n != 10: a, b = a[:, :52], b[:, :52]
    return (a & b).sum() / max(1, (a | b).sum())


def flash(img):
    """How much of the opponent's rows is blinding white."""
    return float((cut(img, ROWS)[::4, ::4].min(2) > 225).mean())


class Counter:
    """see(time, img) -> list of reasons to save this picture."""
    def __init__(self):
        t = np.load(TEMPLATES)
        self.templates = {int(k): t[k] for k in t.files}
        self.value = self.maybe = None
        self.rose = False  # the hand grew: usually a new round, but a card may already have been played
        self.jobs = []  # [reason, earliest, latest]

    def read(self, img):
        m = ink(img)
        if m is None:
            return None
        score, n = max((same(m, t, n), n) for n, t in self.templates.items())
        return n if score > 0.72 else None

    def see(self, now, img):
        n = self.read(img)
        if n is not None and n == self.maybe and n != self.value:  # seen twice in a row
            # a match starts at 10, so a lower first number means the first card was just played
            first, old, self.value = self.value is None, 10 if self.value is None else self.value, n
            # 3 new cards, or a full hand: nothing played yet, the drop that follows will tell.
            # Started in the middle of a match: a card may be showing, but nobody knows.
            self.rose = old < n < 10 and n - old != 3 or first and n < 9
            if n < old and not self.rose:
                name = f"{old}to{n}"
                self.jobs += [[name + "-shown", now + 0.8, now + 0.8], [name + "-board", now + 4, now + 8]]
        self.maybe = n
        out = []
        for j in list(self.jobs):
            if now >= j[2] or now >= j[1] and n is not None and flash(img) < 0.004:
                out.append(j[0]); self.jobs.remove(j)
        return out
