"""Rangnge engine screen: orders explorer (left), work in progress (centre), properties + timeline (right)."""
from __future__ import annotations

import html
import os
import threading
import traceback
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel,
                               QLineEdit, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton, QSplitter,
                               QTextBrowser, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

import gdrive
import orders
from core import fmt_ts

FLAG = {  # dot colour per state (Sokola palette; no red)
    "asks": "#DB8806",
    "listed": "#9A9080", "downloaded": "#DFB044", "transcribing": "#DB8806", "transcribed": "#DB8806",
    "sent": "#465A0C", "cleared": "#B9B19A", "failed": "#785E44", "superseded": "#B9B19A",
}
SORTS = [("By status", "state"), ("By user", "user"), ("By recording name", "name"), ("Newest first", "new")]


class _Bg(QObject):
    done = Signal(object, object)       # callback, result
    failed = Signal(object, str)        # callback, message
    progress = Signal(float, str)


def human_size(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit in ("B", "KB") else f"{n:.1f} {unit}"
        n /= 1024


def when(iso: str | None) -> str:
    if not iso:
        return ""
    try:
        return datetime.fromisoformat(iso).astimezone().strftime("%d %b %Y, %H:%M")
    except Exception:
        return iso


class EngineView(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win                     # MainWindow: queue, worker, settings, log
        self.book = orders.OrderBook()
        self.book.recover()                # nothing is being transcribed yet, whatever a crash left behind
        self.bg = _Bg()
        self.bg.done.connect(lambda cb, r: cb and cb(r))
        self.bg.failed.connect(self._on_bg_failed)
        self.bg.progress.connect(self._on_progress)
        self.busy = False
        self.current_id = None
        self._build()
        self.refresh()
        self.clean_timer = QTimer(self, interval=10 * 60 * 1000, timeout=self.auto_clear)   # local only, no network
        self.clean_timer.start()
        QTimer.singleShot(2000, self.auto_clear)

    # ------------------------------------------------------------------ layout
    def _build(self):
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        bar = QWidget(objectName="enginebar")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(14, 8, 14, 8)
        self.account = QLabel("")
        self.account.setTextFormat(Qt.RichText)
        self.b_connect = QPushButton("Connect Google account")
        self.b_connect.clicked.connect(self.connect_google)
        self.b_sync = QPushButton("Sync orders", objectName="star")
        self.b_sync.setToolTip("Look once for new orders and download them (needs internet)")
        self.b_sync.clicked.connect(self.sync)
        self.b_send = QPushButton("Send back")
        self.b_send.setToolTip("Upload finished transcripts to the users' Drives (needs internet)")
        self.b_send.clicked.connect(self.send_all)
        self.b_clear = QPushButton("Clear cache")
        self.b_clear.clicked.connect(self.clear_all)
        b_open = QPushButton("Open cache folder")
        b_open.clicked.connect(lambda: os.startfile(str(orders.cache_root())) if os.name == "nt" else None)
        bl.addWidget(self.account, 1)
        for b in (self.b_connect, self.b_clear, b_open, self.b_send, self.b_sync):
            bl.addWidget(b)
        v.addWidget(bar)

        split = QSplitter(Qt.Horizontal)
        split.setHandleWidth(1)
        # left: explorer
        left = QWidget(objectName="sidebar")
        ll = QVBoxLayout(left)
        ll.setContentsMargins(10, 10, 6, 10)
        row = QHBoxLayout()
        row.addWidget(QLabel("ORDERS", objectName="section"))
        row.addStretch(1)
        self.sort = QComboBox()
        for lab, key in SORTS:
            self.sort.addItem(lab, key)
        self.sort.setCurrentIndex(max(0, self.sort.findData(self.win.settings.value("engine_sort", "state"))))
        self.sort.currentIndexChanged.connect(lambda _i: (self.win.settings.setValue("engine_sort", self.sort.currentData()), self.refresh()))
        row.addWidget(self.sort)
        ll.addLayout(row)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setColumnCount(1)
        self.tree.setIndentation(14)
        self.tree.itemSelectionChanged.connect(self.on_select)
        ll.addWidget(self.tree, 1)
        self.legend = QLabel("")
        self.legend.setWordWrap(True)
        self.legend.setTextFormat(Qt.RichText)
        ll.addWidget(self.legend)
        split.addWidget(left)
        # centre: activity
        mid = QWidget()
        ml = QVBoxLayout(mid)
        ml.setContentsMargins(16, 14, 16, 12)
        self.title = QLabel("Rangnge engine", objectName="docTitle")
        self.title.setStyleSheet("font-size: 17pt; font-weight: 700;")
        self.sub = QLabel("")
        self.sub.setWordWrap(True)
        self.sub.setObjectName("muted")
        ml.addWidget(self.title)
        ml.addWidget(self.sub)
        self.pbar = QProgressBar()
        self.pbar.setTextVisible(False)
        self.pbar.setFixedHeight(6)
        self.pbar.hide()
        ml.addWidget(self.pbar)
        self.actions = QHBoxLayout()
        ml.addLayout(self.actions)
        self.preview = QPlainTextEdit(readOnly=True)
        self.preview.setPlaceholderText("The transcript appears here once the engine has made it. "
                                        "Editing happens in the web app, by the person who ordered it.")
        ml.addWidget(self.preview, 1)
        self.elog = QPlainTextEdit(readOnly=True)
        self.elog.setMaximumHeight(110)
        ml.addWidget(self.elog)
        split.addWidget(mid)
        # right: properties
        self.props = QTextBrowser()
        self.props.setOpenExternalLinks(False)
        self.props.setMinimumWidth(300)
        split.addWidget(self.props)
        split.setSizes([300, 700, 380])
        split.setStretchFactor(1, 1)
        v.addWidget(split, 1)

    # ------------------------------------------------------------------ helpers
    def log(self, msg):
        self.elog.appendPlainText(f"{datetime.now():%H:%M}  {msg}")
        self.win.log(msg)

    def run_bg(self, fn, then=None, label=""):
        """Run network work off the window thread."""
        def go():
            try:
                self.bg.done.emit(then, fn())
            except Exception as e:  # noqa: BLE001
                from gui import tech_log
                tech_log(traceback.format_exc())
                self.bg.failed.emit(then, f"{type(e).__name__}: {e}" if not isinstance(e, gdrive.Offline) else "offline")
        self._set_busy(True, label)
        threading.Thread(target=go, daemon=True).start()

    def _set_busy(self, on, label=""):
        self.busy = on
        for b in (self.b_sync, self.b_send, self.b_clear, self.b_connect):
            b.setEnabled(not on)
        self.pbar.setVisible(on)
        self.pbar.setRange(0, 0)
        if label:
            self.sub.setText(label)

    def _on_bg_failed(self, _cb, msg):
        self._set_busy(False)
        if msg == "offline":
            self.sub.setText("You seem to be offline. Connect to Wi-Fi, then press the button again.")
        elif "sign-in expired" in msg or "NotConnected" in msg:
            self.sub.setText("The engine's Google sign-in has expired. Press “Connect Google account”.")
        else:
            self.sub.setText("That did not work: " + msg)
        self.log(msg)
        self.refresh()

    def _on_progress(self, f, text):
        self.pbar.setRange(0, 1000)
        self.pbar.setValue(int(f * 1000))
        if text:
            self.sub.setText(text)

    def drive(self):
        try:
            return gdrive.Drive()
        except gdrive.NotConnected:
            return None

    # ------------------------------------------------------------------ account
    def update_account(self):
        rec = gdrive.load_refresh()
        if rec.get("email"):
            self.account.setText(f"<b>Rangnge engine</b> · the brain on this laptop · connected as {html.escape(rec['email'])}")
            self.b_connect.setText("Disconnect")
        else:
            self.account.setText("<b>Rangnge engine</b> · not connected to Google yet")
            self.b_connect.setText("Connect Google account")

    def connect_google(self):
        if gdrive.load_refresh().get("email"):
            if QMessageBox.question(self, "Disconnect", "Remove this laptop's key to the engine's Google account?\n\n"
                                    "Orders already in the cache stay until you clear them.") == QMessageBox.Yes:
                gdrive.save_refresh(None)
                self.update_account()
            return
        s = self.win.settings
        dlg = QDialog(self)
        dlg.setWindowTitle("Connect Google account")
        f = QFormLayout(dlg)
        f.addRow(QLabel("Use the Google account people will send their orders to.\n"
                        "Paste the Desktop client from Google Cloud (docs/GOOGLE-SETUP.md, step 8)."))
        cid = QLineEdit(s.value("engine_client_id", ""))
        sec = QLineEdit(s.value("engine_client_secret", ""))
        sec.setEchoMode(QLineEdit.Password)
        f.addRow("Client ID", cid)
        f.addRow("Client secret", sec)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        f.addRow(bb)
        if dlg.exec() != QDialog.Accepted or not cid.text().strip():
            return
        s.setValue("engine_client_id", cid.text().strip())
        s.setValue("engine_client_secret", sec.text().strip())
        self.run_bg(lambda: gdrive.sign_in(cid.text().strip(), sec.text().strip()),
                    lambda rec: (self._set_busy(False), self.update_account(),
                                 self.sub.setText(f"Connected as {rec.get('email')}. Press “Sync orders” to look for work.")),
                    "A browser window opened: sign in with the engine's account and allow access…")

    # ------------------------------------------------------------------ sync and download
    def sync(self):
        d = self.drive()
        if not d:
            return self.connect_google()

        def listed(new):
            self._set_busy(False)
            waiting, asks = self.book.by_state("listed"), self.book.by_state("asks")
            self.refresh()
            if asks:
                self.current_id = asks[0]["id"]
                self.refresh()
            if not waiting:
                self.sub.setText(f"{len(asks)} order(s) are waiting for your yes: choose one on the left." if asks
                                 else f"Checked at {datetime.now():%H:%M}. No new orders.")
                return
            total = sum(o.get("size", 0) for o in waiting)
            m = gdrive.metered()
            if m and QMessageBox.question(
                    self, "Metered connection",
                    f"You seem to be on a metered connection (phone hotspot or mobile data).\n\n"
                    f"{len(waiting)} recording(s), {human_size(total)} in total, would be downloaded now.\n"
                    "Download anyway? (You can wait for Wi-Fi and press Sync again.)") != QMessageBox.Yes:
                self.sub.setText("Waiting for Wi-Fi. The orders are listed; press Sync again to download them.")
                return
            self.download_next(d)

        self.run_bg(lambda: orders.sync(d, self.book, self.say), listed, "Looking for new orders…")

    def download_next(self, d, tried=()):
        waiting = [o for o in self.book.by_state("listed") if o["id"] not in tried]
        if not waiting:
            self._set_busy(False)
            self.refresh()
            left = len(self.book.by_state("listed"))
            if left:
                self.sub.setText(f"{left} recording(s) could not be downloaded; see their notes. Press Sync to try again.")
            if not (self.win.queue or self.win.running):       # a transcript that was ready before the last download ended
                self.offer_send(auto=True)
            return
        o = waiting[0]

        def prog(f):
            self.bg.progress.emit(f, f"Downloading {o['file']} — {f * 100:.0f}%")

        def go():                             # one order that does not work never holds up the others
            try:
                return orders.download(d, self.book, o, prog, log=self.say)
            except (gdrive.Offline, gdrive.NotConnected):
                raise
            except Exception as e:  # noqa: BLE001
                self.book.set(o, None, message=f"Could not be downloaded: {e}")
                return e

        def got(audio):
            if isinstance(audio, Path):
                self.log(f"Downloaded {o['file']} from {o['user'].get('name') or o['user'].get('email')}.")
                self.queue_transcription(o, audio)
            else:
                self.log(f"{o['file']}: {o.get('message') or audio}")
            self.download_next(d, (*tried, o["id"]))

        self.run_bg(go, got, f"Downloading {o['file']}…")

    def queue_transcription(self, o, audio: Path):
        extra = {"from_order": o["id"], "vault": str(audio.parent), "language": o.get("language") or "id",
                 "engine": "local"}
        sp = str(o.get("speakers", "auto"))
        if sp.isdigit():
            extra["num_speakers"] = int(sp)
        if sp == "none":
            extra["diarize"] = False
        if o.get("mode") == "speakers":
            extra["relabel_only"] = True
        self.book.set(o, "transcribing")
        self.win.queue.append((audio, extra))
        self.win.next_job()
        self.refresh()

    # ------------------------------------------------------------------ after the transcriber
    def job_progress(self, audio, frac, line):
        oid = self.win.order_jobs.get(audio)
        o = self.book.get(oid)
        if not o:
            return
        self.pbar.show()
        if frac < 0:
            self.pbar.setRange(0, 0)
            self.sub.setText(f"Preparing {o['file']}…")
            return
        self.pbar.setRange(0, 1000)
        self.pbar.setValue(int(frac * 1000))
        self.sub.setText(f"Transcribing {o['file']} — {frac * 100:.0f}%")
        if oid == self.current_id and line:
            self.preview.appendPlainText(line)

    TELL = {"unreadable": "The sound in this recording could not be read. The file may be damaged, or its upload was not finished.",
            "silent": "No speech was heard in this recording.",
            "speakers": "The voices in this recording could not be told apart. Your transcript was left as it was.",
            "memory": "This recording is too long for this laptop. Please cut it into shorter parts."}

    def job_done(self, oid, ok, msg=""):
        o = self.book.get(oid)
        if not o:
            return
        if o["state"] != "transcribing":      # cleared or replaced while it was running
            self.refresh()
            return
        kind, _, text = msg.partition("|")
        if ok:
            orders.mark_transcribed(self.book, o)
        elif kind == "cancelled":
            self.book.set(o, "downloaded", message="Stopped; press Transcribe to continue.")
        elif kind == "network":               # nothing wrong with the order: this laptop has no speech model yet
            self.book.set(o, "downloaded", message="The speech model could not be downloaded. Check the internet, then press Transcribe now.")
        else:
            self.book.fail(o, text or msg, self.TELL.get(kind, ""))
        if not self.busy:
            self.pbar.hide()
        self.refresh()
        if self.win.queue or kind in ("cancelled", "network"):            # more work waiting: send everything at the end
            return
        self.offer_send(auto=True)

    def offer_send(self, auto=False):
        ready = self.book.by_state("transcribed")
        if self.busy or not (ready or self.untold()):
            return
        if not gdrive.online():
            self.sub.setText(f"{len(ready)} transcript(s) ready. You are offline: connect to Wi-Fi and press “Send back”.")
            return
        if auto and gdrive.metered():
            self.sub.setText(f"{len(ready)} transcript(s) ready. You seem to be on a metered connection; "
                             "press “Send back” when you are on Wi-Fi (it is small: text only).")
            return
        self.send_all()

    def untold(self):
        return [o for o in self.book.by_state("failed") if o.get("tell")]

    def say(self, msg):
        """Log from any thread."""
        self.bg.done.emit(self.log, msg)

    def accept(self, o):
        orders.accept(self.book, o)
        self.refresh()
        d = self.drive()
        if d and not self.busy:
            self.download_next(d)

    def decline(self, o):
        orders.decline(self.book, o)
        self.refresh()
        if self.drive() and gdrive.online():
            self.send_all()

    def fetch_again(self, o):
        self.book.set(o, "listed")
        d = self.drive()
        if d and not self.busy:
            self.download_next(d)
        self.refresh()

    def send_all(self):
        d = self.drive()
        if not d:
            return self.connect_google()
        if not (self.book.by_state("transcribed") or self.untold()):
            self.sub.setText("Nothing waiting to be sent.")
            return
        tried = {o["id"] for o in (*self.book.by_state("transcribed"), *self.untold())}

        def sent(res):
            n, trouble = res
            self._set_busy(False)
            self.refresh()
            for t in trouble:
                self.log(t)
            self.sub.setText(f"Sent {n} transcript(s) back. Cached files are deleted an hour after sending (or now, with Clear cache)."
                             + (f" {len(trouble)} could not be sent; they stay here, press Send back to try again." if trouble else ""))
            later = {o["id"] for o in (*self.book.by_state("transcribed"), *self.untold())} - tried
            if later and not (self.win.queue or self.win.running):         # finished while the others were being sent
                self.offer_send(auto=True)

        self.run_bg(lambda: orders.send_all(d, self.book, self.say), sent,
                    "Sending transcripts back…")

    # ------------------------------------------------------------------ cache
    def auto_clear(self):
        n = orders.auto_clear(self.book, 1.0)
        if n:
            self.log(f"Deleted the cached files of {n} sent order(s). Only their history stays.")
            self.refresh()

    def clear_all(self):
        unsent = self.book.by_state("listed", "downloaded", "transcribing", "transcribed")
        with_files = [o for o in self.book.orders.values() if o.get("cache") and Path(o["cache"]).exists()]
        if not with_files:
            self.sub.setText("The cache is already empty.")
            return
        warn = ""
        if unsent:
            warn = (f"\n\n{len(unsent)} order(s) are not sent back yet; their work would be lost and they "
                    "would need to be downloaded and transcribed again.")
        if QMessageBox.question(self, "Clear cache",
                                f"Delete all cached recordings, transcripts and voice data ({human_size(orders.cache_size())})?"
                                f"{warn}\n\nThe order history stays. To work on a recording again, the person "
                                "re-sends it from the web app.") != QMessageBox.Yes:
            return
        if self.win.running and any(str(self.win.running).startswith(o["cache"]) for o in with_files):
            self.win.cancel_jobs()
        for o in with_files:
            orders.clear(self.book, o)
            if o["state"] in ("listed", "downloaded", "transcribing", "transcribed"):
                self.book.fail(o, "Cache cleared before sending. Press “Fetch again” to start over.",
                               "The engine stopped before this recording was finished. Please send it again.")
        self.refresh()
        self.sub.setText("Cache cleared. Only the order history is left on this laptop.")

    def clear_one(self, o):
        if o["state"] == "transcribed" and QMessageBox.question(
                self, "Delete files", "This transcript has not been sent back yet. Delete it anyway?") != QMessageBox.Yes:
            return
        if not orders.clear(self.book, o):
            self.sub.setText("Those files are still in use. They will be deleted a little later.")
        elif o["state"] in ("downloaded", "transcribed"):
            self.book.fail(o, "Deleted before sending. Press “Fetch again” to start over.",
                           "The engine stopped before this recording was finished. Please send it again.")
        self.refresh()

    # ------------------------------------------------------------------ explorer
    def refresh(self):
        self.update_account()
        key = self.sort.currentData()
        items = list(self.book.orders.values())
        rank = {s: i for i, s in enumerate(orders.ORDER_OF_STATES)}
        if key == "state":
            items.sort(key=lambda o: (rank.get(o["state"], 9), o["file"].lower()))
        elif key == "name":
            items.sort(key=lambda o: o["file"].lower())
        else:
            items.sort(key=lambda o: o.get("times", {}).get("listed", ""), reverse=True)
        groups: dict[str, list] = {}
        for o in items:
            groups.setdefault(o["user"].get("name") or o["user"].get("email") or "someone", []).append(o)
        users = sorted(groups) if key in ("user", "name") else list(groups)
        self.tree.blockSignals(True)
        self.tree.clear()
        sel = None
        for u in users:
            top = QTreeWidgetItem([f"{u}  ·  {len(groups[u])}"])
            top.setFlags(Qt.ItemIsEnabled)
            f = top.font(0)
            f.setBold(True)
            top.setFont(0, f)
            self.tree.addTopLevelItem(top)
            for o in groups[u]:
                it = QTreeWidgetItem([f"{o['file']}\n{orders.STATES.get(o['state'], o['state'])}"])
                it.setData(0, Qt.UserRole, o["id"])
                it.setToolTip(0, orders.STATES.get(o["state"], ""))
                it.setIcon(0, _dot(FLAG.get(o["state"], "#9A9080")))
                top.addChild(it)
                if o["id"] == self.current_id:
                    sel = it
            top.setExpanded(True)
        self.tree.blockSignals(False)
        if sel:
            self.tree.setCurrentItem(sel)
        counts = {s: len(self.book.by_state(s)) for s in orders.STATES}
        self.legend.setText(" · ".join(f"<span style='color:{FLAG[s]}'>●</span> {orders.STATES[s].split(',')[0]} {n}"
                                       for s, n in counts.items() if n) or "No orders yet.")
        ready = counts.get("transcribed", 0)
        self.b_send.setText(f"Send back ({ready})" if ready else "Send back")
        size = orders.cache_size()
        self.b_clear.setText(f"Clear cache ({human_size(size)})" if size else "Clear cache")
        if not self.busy and not self.current_id:
            self.sub.setText("Press “Sync orders” to look for transcription orders. Nothing runs in the background.")
        self.show_order()

    def on_select(self):
        it = self.tree.currentItem()
        oid = it.data(0, Qt.UserRole) if it else None
        if oid:
            self.current_id = oid
            self.show_order()

    def show_order(self):
        o = self.book.get(self.current_id) if self.current_id else None
        while self.actions.count():
            w = self.actions.takeAt(0).widget()
            if w:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        if not o:
            self.title.setText("Rangnge engine")
            self.props.setHtml(self._about_html())
            self.preview.clear()
            return
        self.title.setText(Path(o["file"]).stem)
        cache = Path(o["cache"]) if o.get("cache") else None
        has_files = bool(cache and cache.exists())
        if o["state"] == "asks":
            self._action("Accept", lambda: self.accept(o), primary=True)
            self._action("Not this one", lambda: self.decline(o))
        if o["state"] == "failed" and not has_files and o.get("audio_id") and not self.busy:
            self._action("Fetch again", lambda: self.fetch_again(o), primary=True)
        if o["state"] in ("downloaded", "failed") and has_files and not self.win.running:
            self._action("Transcribe now", lambda: self.queue_transcription(o, orders.local_audio(o)), primary=True)
        if o["state"] == "transcribed":
            self._action("Send back", self.send_all, primary=True)
        if has_files:
            self._action("Delete cached files", lambda: self.clear_one(o))
        self.actions.addStretch(1)
        md = orders.local_audio(o).with_name(orders.local_audio(o).stem + ".transcript.md") if has_files else None
        if md and md.exists():
            self.preview.setPlainText(md.read_text(encoding="utf-8"))
        elif o["state"] == "asks":
            who = o["user"].get("name") or o["user"].get("email") or "Someone"
            self.preview.setPlainText(f"{who} would like this laptop to transcribe “{o['file']}”.\n\n"
                                      + "\n".join("•  " + w for w in o.get("why", []))
                                      + "\n\nAccept only if you know them and expected this. You are asked once for each person, and "
                                        "again whenever an order names files that belong to somebody else.")
        elif o["state"] in ("cleared",):
            self.preview.setPlainText("The files were deleted from this laptop after they were sent back.\n\n"
                                      "Only this history is kept. To transcribe the recording again, the person "
                                      "re-sends it from the web app; it will then be downloaded again.")
        else:
            self.preview.clear()
        self.props.setHtml(self._order_html(o))

    def _action(self, text, fn, primary=False):
        b = QPushButton(text, self)
        if primary:
            b.setObjectName("primary")
        b.clicked.connect(fn)
        self.actions.addWidget(b)

    # ------------------------------------------------------------------ properties panel
    def _order_html(self, o):
        from gui import T
        e = html.escape
        mu, fa, ts = T["muted"], T["faint"], T["ts"]
        dur = o.get("duration")
        rows = [
            ("Ordered by", f"{e(o['user'].get('name') or '')}<br><span style='color:{mu}'>{e(o['user'].get('email', ''))}</span>"),
            ("Status", f"<span style='color:{FLAG.get(o['state'])}'>●</span> {e(orders.STATES.get(o['state'], o['state']))}"),
            ("Recorded on", e(o.get("recorded") or "—")),
            ("File", e(o["file"])), ("Size", human_size(o.get("size") or 0)),
            ("Length", fmt_ts(dur) if dur else "—"), ("Language", e(o.get("language") or "")),
            ("Speakers asked", e(str(o.get("speakers", "auto")))),
            ("Order type", "words and speakers" if o.get("mode") != "speakers" else "speakers only"),
        ]
        if o.get("folder"):
            rows.append(("Their folder", e(o["folder"])))
        table = "".join(f"<tr><td style='color:{mu};padding:3px 10px 3px 0;vertical-align:top'>{k}</td>"
                        f"<td style='padding:3px 0'>{v}</td></tr>" for k, v in rows)
        desc = (f"<p style='margin:10px 0;font-style:italic'>“{e(o['description'])}”</p>" if o.get("description") else "")
        voices = o.get("voices") or []
        vh = ("<h4 style='margin:14px 0 4px'>Speakers found</h4>" + ", ".join(e(x) for x in voices)
              + f"<br><span style='color:{mu}'>Named by the person in the web app (anonymous codes by default).</span>"
              ) if voices else ""
        events = [(h.get("at"), h.get("what"), h.get("by", "")) for h in o.get("history", [])]
        t = o.get("times", {})
        local = [("listed", "found by Sync"), ("cleared", "cached files deleted")]
        if not any(h.get("what") == "transcribed" for h in o.get("history", [])) and t.get("transcribed"):
            local.append(("transcribed", "transcribed on this laptop"))
        for k, label in local:
            if t.get(k):
                events.append((t[k], label, "this laptop"))
        if o.get("cache_deleted"):
            events.append((o["cache_deleted"], "cached files deleted", "this laptop"))
        seen, tl = set(), []
        for at, what, by in sorted(events, key=lambda x: x[0] or ""):
            if (what, (at or "")[:16]) in seen:
                continue
            seen.add((what, (at or "")[:16]))
            tl.append(f"<tr><td style='color:{ts};padding:2px 10px 2px 0;white-space:nowrap;vertical-align:top'>{when(at)}</td>"
                      f"<td>{e(what or '')}<br><span style='color:{fa};font-size:8pt'>{e(by or '')}</span></td></tr>")
        msg = f"<p style='color:#785E44'>{e(o['message'])}</p>" if o.get("message") else ""
        return (f"<h3 style='margin:0 0 6px;font-family:Averia Libre,Georgia'>{e(Path(o['file']).stem)}</h3>{desc}"
                f"<table>{table}</table>{vh}{msg}<h4 style='margin:16px 0 4px'>Timeline</h4><table>{''.join(tl)}</table>")

    def _about_html(self):
        return ("<h3 style='font-family:Averia Libre,Georgia'>The brain on this laptop</h3>"
                "<p>People who use the Rangnge web app can ask this laptop to transcribe their recordings. "
                "Their orders appear on the left when you press <b>Sync orders</b>.</p>"
                "<p>Recordings are kept here only while they are being worked on: an hour after the transcript is "
                "sent back, the files are deleted (those of a failed order after a week). The history of each order stays.</p>"
                "<p style='opacity:.75'>Nothing runs in the background. The internet is used only when you press "
                "Sync orders or Send back.</p>")


def _dot(colour):
    from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
    pm = QPixmap(14, 14)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor(colour))
    p.setPen(Qt.NoPen)
    p.drawEllipse(2, 2, 10, 10)
    p.end()
    return QIcon(pm)
