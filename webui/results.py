"""Saves the forms to one CSV per part in results/."""
import csv
from pathlib import Path

from . import survey


class ResultsStore:
    def __init__(self, folder, log):
        self.dir = Path(folder).expanduser()
        self.log = log

    def to_dict(self):
        return {"dir": str(self.dir), "next_order": survey.next_order(self.sessions())}

    def sessions(self):
        """(participant, order) of every saved session, oldest first."""
        first = {}
        for part in survey.SURVEYS:
            path = self.path(part)
            if not path.exists():
                continue
            with open(path, newline="") as f:
                for row in csv.DictReader(f):
                    try:
                        key = (row["participant"], int(row["order"]))
                    except (KeyError, TypeError, ValueError):
                        continue
                    first[key] = min(first.get(key, row["submitted_at"]), row["submitted_at"])
        return sorted(first, key=first.get)

    def path(self, part):
        return self.dir / f"{survey.SURVEYS[part]['sheet'].replace(' ', '_').lower()}.csv"

    def save(self, part, row):
        path = self.path(part)
        self.dir.mkdir(parents=True, exist_ok=True)
        columns = survey.columns(part)
        if path.exists():
            with open(path, newline="") as f:
                reader = csv.DictReader(f)
                old, header = list(reader), list(reader.fieldnames or [])
            if header != columns:                   # the questions changed: keep old columns, add new ones
                columns = header + [c for c in columns if c not in header]
                with open(path, "w", newline="") as f:
                    writer = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
                    writer.writeheader()
                    writer.writerows(old)
        is_new = not path.exists()
        with open(path, "a", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
            if is_new:
                writer.writeheader()
            writer.writerow(row)
        self.log.emit(f"saved {survey.SURVEYS[part]['sheet']} for {row['participant']} to {path}")
        return path
