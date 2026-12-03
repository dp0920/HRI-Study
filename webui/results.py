"""Where survey answers go: a CSV per part in results/ (always), and a Google Sheet (if set up).

The Google Sheet is reached through a small Apps Script web app (webui/google_sheet.gs): the server
POSTs each row as JSON with a shared token, and the script appends it to the tab named after the
part, adding header columns as needed. Rows wait in results/unsent.jsonl until the sheet accepts
them, so nothing is lost when the Wi-Fi drops: they are retried every RETRY_S seconds and after
every new submission.

Set it up in google_sheet.json at the project root (never committed):
    {"url": "https://script.google.com/macros/s/.../exec", "token": "the SECRET in the script"}
"""
import csv
import json
import threading
import urllib.request
from pathlib import Path

from . import survey

RESULTS_DIR = "results"
SHEET_CONFIG = "google_sheet.json"
RETRY_S = 30


class SheetClient:
    def __init__(self, url, token, unsent_path, log, on_change=lambda: None, post=None):
        self.url, self.token = url, token
        self.unsent_path = Path(unsent_path)
        self.log = log
        self.on_change = on_change
        self.post = post or self._post
        self.last_error = None
        self.sent = 0
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self.pending = []
        if self.unsent_path.exists():
            with open(self.unsent_path) as f:
                self.pending = [json.loads(line) for line in f if line.strip()]
        threading.Thread(target=self._work, daemon=True).start()
        if self.pending:
            self._wake.set()

    def to_dict(self):
        return {"configured": True, "unsent": len(self.pending), "sent": self.sent, "error": self.last_error}

    def send(self, sheet, columns, row):
        with self._lock:
            self.pending.append({"sheet": sheet, "columns": columns, "row": row})
            self._save()
        self._wake.set()

    def flush(self):
        """Try to send everything now, on this thread (tests use this)."""
        self._send_all()

    def _save(self):
        self.unsent_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.unsent_path, "w") as f:
            for item in self.pending:
                f.write(json.dumps(item) + "\n")

    def _post(self, payload):
        req = urllib.request.Request(self.url, data=json.dumps(payload).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=20) as resp:   # Apps Script redirects once; urllib follows
            return json.loads(resp.read().decode() or "{}")

    def _send_all(self):
        while True:
            with self._lock:
                if not self.pending:
                    return
                item = self.pending[0]
            try:
                answer = self.post(item | {"token": self.token})
                if not answer.get("ok"):
                    raise RuntimeError(answer.get("error") or "the sheet said no")
            except Exception as exc:
                error = f"Google Sheet: {exc}. Saved in results/; will retry."
                if error != self.last_error:
                    self.log.emit(error, "warn")
                self.last_error = error
                self.on_change()
                return
            with self._lock:
                self.pending.pop(0)
                self._save()
            self.sent += 1
            if self.last_error:
                self.log.emit("Google Sheet reachable again")
            self.last_error = None
            self.log.emit(f"sent to the Google Sheet ({item['sheet']})")
            self.on_change()

    def _work(self):
        while True:
            self._wake.wait(RETRY_S)
            self._wake.clear()
            self._send_all()


class ResultsStore:
    def __init__(self, out_dir, log, sheet=None):
        self.dir = Path(out_dir) / RESULTS_DIR
        self.log = log
        self.sheet = sheet

    @classmethod
    def from_config(cls, project_root, log):
        """A store that also sends to the Google Sheet if google_sheet.json is filled in."""
        path = Path(project_root) / SHEET_CONFIG
        sheet = None
        if path.exists():
            try:
                cfg = json.loads(path.read_text())
                if cfg.get("url") and cfg.get("token"):
                    sheet = SheetClient(cfg["url"], cfg["token"],
                                        Path(project_root) / RESULTS_DIR / "unsent.jsonl", log)
            except ValueError as exc:
                log.emit(f"{SHEET_CONFIG} isn't valid JSON ({exc}): saving to results/ only", "warn")
        if sheet is None:
            log.emit(f"Google Sheet not set up ({SHEET_CONFIG}): survey answers are saved to results/ only")
        return cls(project_root, log, sheet)

    def to_dict(self):
        return self.sheet.to_dict() if self.sheet else {"configured": False}

    def save(self, part, row):
        name = survey.SURVEYS[part]["sheet"]
        cols = survey.columns(part)
        path = self.dir / f"{name.replace(' ', '_').lower()}.csv"
        self.dir.mkdir(parents=True, exist_ok=True)
        is_new = not path.exists()
        with open(path, "a", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
            if is_new:
                writer.writeheader()
            writer.writerow(row)
        self.log.emit(f"saved {name} for {row['participant']} to {path.relative_to(self.dir.parent)}")
        if self.sheet:
            self.sheet.send(name, cols, {c: row.get(c, "") for c in cols})
        return path
