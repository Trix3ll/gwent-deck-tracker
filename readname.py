"""Read the card name from the panel Gwent shows when the opponent plays a card."""
import difflib, io, json, pathlib, re, subprocess, sys
import numpy as np
from PIL import Image, ImageOps

PANEL = (1684, 206, 2070, 264)  # name line, scaled from 2560x1440

def clean(s): return re.sub(r"[^a-z0-9]", "", s.lower())

class Names:
    def __init__(self, decks_json):
        cards = json.loads(pathlib.Path(decks_json).read_text(encoding="utf-8"))["cards"]
        self.names = {}
        for i, c in cards.items():
            if c["type"] not in ("leader", "stratagem"): self.names.setdefault(clean(c["name"]), (c["name"], i))

    def read(self, img):
        k = img.width / 2560
        crop = img.crop([round(v * k) for v in PANEL]).convert("RGB")
        a = np.asarray(crop).min(2)  # white text on a coloured bar
        im = ImageOps.expand(ImageOps.invert(Image.fromarray(a)).resize((crop.width * 3, crop.height * 3), Image.Resampling.LANCZOS), 30, 255)
        im = ImageOps.autocontrast(im)
        b = io.BytesIO(); im.save(b, "PNG")
        run = subprocess.run(["tesseract", "-", "-", "--psm", "7", "-l", "afr"], input=b.getvalue(), capture_output=True)
        if run.returncode: raise OSError("tesseract: " + (run.stderr.decode(errors="replace").strip().splitlines() or ["failed"])[0])
        text = run.stdout.decode(errors="replace").strip()
        m = difflib.get_close_matches(clean(text), self.names, 1, 0.75)
        return (self.names[m[0]] if m else None), text

if __name__ == "__main__":
    n = Names(sys.argv[1])
    for f in sys.argv[2:]: print(f, *n.read(Image.open(f)), sep=" | ")
