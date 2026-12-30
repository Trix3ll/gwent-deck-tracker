"""See which leader the opponent has, from the icon at the left edge. Icons in leaders.npz come from gwentdecksearch."""
import pathlib
import numpy as np
from PIL import Image

THEIRS, MINE = (79, 250), (79, 1122)  # middle of the icon, scaled from 2560x1440
SIZE, ROOM = 46, 5  # icon size and how far it may be off, in a 1280x720 picture
# On recordings the right leader scores 0.85 or more and all others stay under 0.6.
SURE, LEAD = 0.72, 0.15


class Leaders:
    def __init__(self, path=pathlib.Path(__file__).resolve().parent / "leaders.npz"):
        self.icons = []
        for i, icon in np.load(path).items():
            a = icon.astype(np.float32)
            w = a[..., 3] / a[..., 3].sum()  # only the icon itself counts, not what is behind it
            c = a[..., :3].transpose(2, 0, 1)
            c = c - (c * w).sum() / 3
            self.icons.append((i, w, c * w / np.sqrt((c * c * w).sum() / 3)))

    @staticmethod
    def cut(img, at=THEIRS):
        k, r = img.shape[1] / 2560, SIZE // 2 + ROOM
        x, y = at
        box = [round(v * k) for v in (x - 2 * r, y - 2 * r, x + 2 * r, y + 2 * r)]
        return Image.fromarray(img[box[1]:box[3], max(0, box[0]):box[2]]).resize((2 * r, 2 * r), Image.Resampling.LANCZOS)

    def read(self, piece):
        """Card id of the leader in a cut-out piece, or None when not sure."""
        a = np.asarray(piece, np.float32)
        spots = np.lib.stride_tricks.sliding_window_view(a, (SIZE, SIZE), (0, 1))
        square = np.lib.stride_tricks.sliding_window_view((a * a).sum(2), (SIZE, SIZE))
        total = np.lib.stride_tricks.sliding_window_view(a.sum(2), (SIZE, SIZE))
        scores = []
        for i, w, c in self.icons:
            mean = np.einsum("yxhw,hw->yx", total, w) / 3
            spread = np.einsum("yxhw,hw->yx", square, w) / 3 - mean ** 2
            like = np.einsum("yxchw,chw->yx", spots, c) / 3
            scores.append((float((like / np.sqrt(np.maximum(spread, 4))).max()), i))
        scores.sort(reverse=True)
        return scores[0][1] if scores[0][0] > SURE and scores[0][0] - scores[1][0] > LEAD else None
