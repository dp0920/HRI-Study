"""Where survey answers go."""
import csv
from pathlib import Path

from . import survey


class ResultsStore:
    def __init__(self, folder, log):
        self.dir = Path(folder).expanduser()
        self.log = log

    def to_dict(self):
        return {"dir": str(self.dir)}

    def path(self, part):
        return self.dir / f"{survey.SURVEYS[part]['sheet'].replace(' ', '_').lower()}.csv"

    def save(self, part, row):
        path = self.path(part)
        self.dir.mkdir(parents=True, exist_ok=True)
        is_new = not path.exists()
        with open(path, "a", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=survey.columns(part), extrasaction="ignore")
            if is_new:
                writer.writeheader()
            writer.writerow(row)
        self.log.emit(f"saved {survey.SURVEYS[part]['sheet']} for {row['participant']} to {path}")
        return path
