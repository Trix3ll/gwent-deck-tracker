#!/usr/bin/env python3
"""Record the Gwent window as still pictures for the card recognition test.

It uses the desktop's normal screen sharing window: you pick the Gwent window yourself.
It never touches the game: no memory reading, no mod, no key presses.
It looks at the opponent's hand counter ("8/10", top right) and saves 2 pictures per card they play:
one while the card is shown, one when the board is calm again. All other pictures are thrown away.
Pictures are saved only on this PC, in recordings/<date and time>/.
It stops by itself when the match ends, or with Ctrl+C.

  python3 record.py              record one match
  python3 record.py --selftest   check saving with a fake picture, no screen sharing
"""
import argparse, datetime, pathlib, secrets, shutil, signal, sys, tempfile, time
import gi
import numpy as np
from PIL import Image
from counter import Counter
from trigger import LOGS, Tail, Trigger
gi.require_version("Gst", "1.0")
gi.require_version("GstApp", "1.0")
from gi.repository import Gio, GLib, GLibUnix, Gst, GstApp

SELFTEST = None  # a folder with recorded pictures; without it the newest recording is used
DEST, PATH = "org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop"
CAST = "org.freedesktop.portal.ScreenCast"
LOOKS = 4  # looks per second
MAX_GB = 2  # stop by itself long before the disk is a problem


def numbered(folder):
    """A temporary folder with links 00.jpg, 01.jpg, ... to a recording's pictures."""
    if not folder:
        there = pathlib.Path(__file__).resolve().parent / "recordings"
        folder = max((d for d in there.glob("2*") if any(d.glob("*_*.jpg"))), default=None)
    pictures = sorted(pathlib.Path(folder).resolve().glob("*.jpg")) if folder else []
    if not pictures:
        sys.exit("No recorded pictures to test with.")
    tmp = tempfile.TemporaryDirectory()
    for n, p in enumerate(pictures):
        (pathlib.Path(tmp.name) / f"{n:02d}.jpg").symlink_to(p)
    return tmp


class Recorder:
    def __init__(self, out, logs=LOGS):
        self.out, self.logs, self.count, self.next = out, logs, 0, 0.0
        self.loop, self.pipe, self.session = GLib.MainLoop(), None, None
        self.bus, self.fail, self.started = None, None, None

    # --- desktop screen sharing ---
    def request(self, method, sig, args, options, then):
        token = "gt" + secrets.token_hex(6)
        me = self.bus.get_unique_name()[1:].replace(".", "_")
        options = dict(options, handle_token=GLib.Variant("s", token))
        sub = []

        def answered(_c, _s, _p, _i, _n, params):
            self.bus.signal_unsubscribe(sub[0])
            code, result = params.unpack()
            if code:
                self.stop("Screen sharing was cancelled." if code == 1 else "Screen sharing was refused by the desktop.")
            else:
                then(result)

        sub.append(self.bus.signal_subscribe(DEST, "org.freedesktop.portal.Request", "Response",
                   f"/org/freedesktop/portal/desktop/request/{me}/{token}", None, Gio.DBusSignalFlags.NONE, answered))
        self.bus.call_sync(DEST, PATH, CAST, method, GLib.Variant(sig, (*args, options)), None, 0, -1, None)

    def share(self):
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        self.request("CreateSession", "(a{sv})", (), {"session_handle_token": GLib.Variant("s", "gt" + secrets.token_hex(6))}, self.created)

    def created(self, r):
        self.session = r["session_handle"]
        # types 2 = a single window, cursor 1 = leave the mouse pointer out
        self.request("SelectSources", "(oa{sv})", (self.session,),
                     {"types": GLib.Variant("u", 2), "multiple": GLib.Variant("b", False), "cursor_mode": GLib.Variant("u", 1)},
                     lambda _r: self.request("Start", "(osa{sv})", (self.session, ""), {}, self.shared))

    def shared(self, r):
        node = r["streams"][0][0]
        reply, fds = self.bus.call_with_unix_fd_list_sync(DEST, PATH, CAST, "OpenPipeWireRemote",
                     GLib.Variant("(oa{sv})", (self.session, {})), GLib.VariantType("(h)"), 0, -1, None, None)
        self.record(f"pipewiresrc fd={fds.get(reply.unpack()[0])} path={node} do-timestamp=true keepalive-time=1000")

    # --- saving pictures ---
    def record(self, source):
        self.open()
        self.pipe = Gst.parse_launch(
            f"{source} ! queue name=limit leaky=downstream max-size-buffers=2 ! "
            f"videoconvert ! video/x-raw,format=RGB ! appsink name=look emit-signals=true sync=false max-buffers=1 drop=true")
        self.counter = Counter()
        self.pipe.get_by_name("look").connect("new-sample", self.look)
        self.pipe.get_by_name("limit").get_static_pad("sink").add_probe(Gst.PadProbeType.BUFFER, self.limit)
        bus = self.pipe.get_bus()
        bus.add_signal_watch()
        bus.connect("message", self.message)
        self.tail, self.trigger = Tail(self.logs), Trigger()
        self.pipe.set_state(Gst.State.PLAYING)
        GLib.timeout_add(100, self.watch)
        GLib.timeout_add_seconds(10, self.report)
        self.say("Ready. Start your match now. It stops by itself at the end.")

    def open(self):
        self.out.mkdir(parents=True)
        self.times = open(self.out / "times.csv", "w")
        self.times.write("picture,clock\n")

    def say(self, text):
        print(text, flush=True)

    def close(self):
        self.times.close()
        self.say(f"Saved {self.count} pictures in {self.out}")

    def limit(self, _pad, _info):
        now = time.monotonic()
        if now < self.next:
            return Gst.PadProbeReturn.DROP
        self.next = max(self.next + 1 / LOOKS, now + 0.5 / LOOKS)
        return Gst.PadProbeReturn.OK

    def seen(self, img):
        for why in self.counter.see(time.monotonic(), img):
            self.count += 1
            name = f"{self.count:03d}_{why}.jpg"
            Image.fromarray(img).save(self.out / name, quality=92)
            self.times.write(f"{name},{datetime.datetime.now().isoformat(timespec='milliseconds')}\n")
            self.times.flush()
            print(f"  picture {self.count}: opponent's hand {why}", flush=True)

    def look(self, sink):
        sample = sink.emit("pull-sample")
        caps, buf = sample.get_caps().get_structure(0), sample.get_buffer()
        w, h = caps.get_value("width"), caps.get_value("height")
        ok, data = buf.map(Gst.MapFlags.READ)
        if not ok:
            return Gst.FlowReturn.OK
        try:
            img = np.frombuffer(data.data, np.uint8).reshape(h, -1)[:, :w * 3].reshape(h, w, 3)
            self.seen(img)
        except Exception as e:  # never die silently inside the video thread
            GLib.idle_add(self.stop, f"Error while looking at the picture: {e!r}")
        finally:
            buf.unmap(data)
        return Gst.FlowReturn.OK

    def watch(self):
        for line in self.tail.lines():
            what = self.trigger.feed(line)
            if what == "end":
                print("Match ended.", flush=True)
                GLib.timeout_add(500, self.stop)
        return True

    def message(self, _bus, m):
        if m.type == Gst.MessageType.ERROR:
            self.stop(f"Recording error: {m.parse_error()[0].message}")
        elif m.type == Gst.MessageType.EOS:
            self.stop()

    def report(self):
        size = sum(f.stat().st_size for f in self.out.glob("*.jpg")) / 1e9
        if size > MAX_GB or shutil.disk_usage(self.out).free < 5e9:
            self.stop("Stopped by itself to save disk space.")
        return True

    def stop(self, why=None):
        if why:
            print(why, flush=True)
        self.fail = why
        self.loop.quit()
        return False

    def run(self, selftest):
        for s in (signal.SIGINT, signal.SIGTERM):
            GLibUnix.signal_add(GLib.PRIORITY_HIGH, s, self.stop)
        if selftest:
            self.links = numbered(SELFTEST)  # kept until the end, then removed by itself
            self.record(f"multifilesrc location={self.links.name}/%02d.jpg caps=image/jpeg,framerate=1/2 ! jpegdec ! videorate ! video/x-raw,framerate=75/1 ! identity sync=true ! capssetter caps=video/x-raw,framerate=0/1")
        else:
            self.say("Pick the Gwent window in the sharing window that opens.")
            self.share()
        self.loop.run()
        if self.pipe:
            self.pipe.set_state(Gst.State.NULL)
            self.close()
        if self.session:
            self.bus.call_sync(DEST, self.session, "org.freedesktop.portal.Session", "Close", None, None, 0, -1, None)
        return 0 if self.pipe else 1


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    Gst.init(None)
    here = pathlib.Path(__file__).resolve().parent
    folder = "selftest-" * a.selftest + datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    out = here / "recordings" / folder
    if a.selftest:  # a fake match made of real pictures in SELFTEST, through the real recorder
        sys.exit(Recorder(out, "/nonexistent").run(True))
    sys.exit(Recorder(out).run(False))
