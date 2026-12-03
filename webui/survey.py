"""The questionnaires (Parts A, B and C), the researcher's round log, counterbalancing, and scoring.

Every submission is checked here, then saved by results.py: a CSV in results/ and, if it is set up,
a row in the Google Sheet. The page builds its forms from SURVEYS, so a question is changed in one
place. Each part's CSV/sheet columns are `columns(part)`.
"""
import itertools
import re
from datetime import datetime

# Condition letters the participant sees -> the study's condition names (config.CONDITIONS).
CONDITIONS = {
    "A": {"study": "haptic", "name": "Haptic",
          "read_aloud": "You will feel a vibration when the sphero gets close to a wall."},
    "B": {"study": "visual", "name": "Visual",
          "read_aloud": "The robot will move its antennas when the sphero gets close to a wall."},
    "C": {"study": "baseline", "name": "None",
          "read_aloud": "No feedback is provided."},
}
LETTERS = tuple(CONDITIONS)
PRACTICE_CONDITION = "C"   # one practice round with no feedback, before round 1
STUDY_K = 1.5              # the same cell size (in Sphero diameters) for every round

# Every order of the 3 conditions: each condition comes in each position twice and follows every
# other condition equally often. Assign orders in turn and recruit in multiples of 6.
ORDERS = {i + 1: list(p) for i, p in enumerate(
    [("A", "B", "C"), ("B", "C", "A"), ("C", "A", "B"), ("A", "C", "B"), ("B", "A", "C"), ("C", "B", "A")])}
ROUNDS = len(LETTERS)

AGREE = ["Strongly disagree", "Disagree", "Somewhat disagree", "Neutral",
         "Somewhat agree", "Agree", "Strongly agree"]
PREFER = ["No", "Yes", "Prefer not to say"]


def likert(qid, text, reverse=False):
    return {"id": qid, "type": "scale", "text": text, "min": 1, "max": 7, "labels": AGREE,
            "reverse": reverse}


def choice(qid, text, options, required=True):
    return {"id": qid, "type": "choice", "text": text, "options": options, "required": required}


def text(qid, prompt, required=False):
    return {"id": qid, "type": "text", "text": prompt, "required": required}


def scale(qid, prompt, lo, hi, low_label, high_label):
    return {"id": qid, "type": "scale", "text": prompt, "min": lo, "max": hi,
            "ends": [low_label, high_label]}


SURVEYS = {
    "A": {
        "title": "Part A: Before you start",
        "sheet": "Part A",
        "sections": [{"questions": [
            choice("age", "What is your age?",
                   ["18–24", "25–34", "35–44", "45–54", "55 or older", "Prefer not to say"]),
            text("gender", "What is your gender? (optional)"),
            choice("hand", "Which hand will you use to drive the sphero?", ["Left", "Right", "Both"]),
            choice("hearing", "Do you have any difficulty hearing sounds at a normal volume?", PREFER),
            choice("touch", "Do you have any condition that reduces your sense of touch or vibration "
                            "in your hands?", PREFER),
            choice("games", "How often do you play video games?",
                   ["Never", "Less than once a month", "Monthly", "Weekly", "Daily"]),
            choice("rc", "Have you driven a remote-controlled toy, drone or robot before?",
                   ["Never", "Once or twice", "Many times"]),
            choice("social_robot", "Have you interacted with a social or desktop robot (for example a "
                                   "Reachy, Pepper or Vector) before?",
                   ["No", "Yes, once or twice", "Yes, many times"]),
            scale("robots", "How do you feel about robots in general?", 1, 7, "Very negative", "Very positive"),
        ]}],
    },
    "B": {
        "title": "Part B: After this round",
        "sheet": "Part B",
        "intro": "Think only about the round you just finished.",
        "sections": [
            {"title": "Enjoyment", "questions": [
                likert("E1", "I enjoyed driving through the maze in this round."),
                likert("E2", "This round was fun."),
                likert("E3", "This round was boring.", reverse=True),
                likert("E4", "The feedback made the maze more fun to play."),
                likert("E5", "I would like to play another maze with this feedback."),
                likert("E6", "This round kept my attention the whole time."),
                likert("E7", "I felt frustrated during this round.", reverse=True),
            ]},
            {"title": "The feedback itself", "questions": [
                likert("F1", "I noticed the feedback every time it happened."),
                likert("F2", "It was easy to understand what the feedback meant."),
                likert("F3", "The feedback helped me avoid the walls."),
                likert("F4", "The feedback was annoying."),
                likert("F5", "The feedback made the robot feel like it was reacting to me."),
            ]},
            {"title": "Overall", "questions": [
                scale("O1", "Overall, how much did you enjoy this round?", 0, 10, "Not at all", "Extremely"),
                scale("O2", "How mentally demanding was this round?", 1, 7, "Very low", "Very high"),
                text("O3", "What did you like or dislike about this feedback?"),
            ]},
        ],
    },
    "C": {
        "title": "Part C: After all the rounds",
        "sheet": "Part C",
        "intro": "As a reminder: " + ", ".join(f"{k} = {v['name']}" for k, v in CONDITIONS.items()) + ".",
        "sections": [{"questions": [
            {"id": "rank", "type": "rank", "required": True,
             "text": f"Rank the {ROUNDS} types of feedback from most enjoyable (1) to least enjoyable "
                     f"({ROUNDS}). Use each number once.",
             "items": [{"id": k, "label": f"{k}: {v['name']}"} for k, v in CONDITIONS.items()]},
            choice("one_more", "If you could play one more maze, which feedback would you choose?", list(LETTERS)),
            choice("most_helpful", "Which feedback helped you most to avoid the walls?", list(LETTERS)),
            text("why_top", "Why was your top-ranked feedback the most enjoyable?"),
            text("why_bottom", "Why was your bottom-ranked feedback the least enjoyable?"),
            text("together", "Would any two types of feedback be more fun together? Which ones, and why?"),
            choice("order_effect", "Did you feel the order of the rounds changed how much you enjoyed them "
                                   "(for example, getting better at driving or getting tired)?",
                   ["No", "A little", "A lot"]),
            text("comments", "Any other comments about the robot, the maze or the study?"),
        ]}],
    },
    "log": {
        "title": "Researcher log",
        "sheet": "Researcher log",
        "researcher": True,
        "sections": [{"questions": [
            text("surface", "Surface"),
            {"id": "time_s", "type": "number", "text": "Time to finish (s)", "required": False, "min": 0},
            {"id": "wall_contacts", "type": "number", "text": "Wall contacts", "required": False, "min": 0},
            choice("finished", "Finished?", ["Y", "N"]),
            text("notes", "Notes"),
        ]}],
    },
}

# columns every row starts with; then the questions, then the scores
SESSION_COLUMNS = ["submitted_at", "participant", "order"]
ROUND_COLUMNS = ["round", "position", "condition_label", "condition"]
SCORES = {"B": ["enjoyment_score", "feedback_quality"]}
EXTRA = {"log": ["k", "maze", "trial", "trial_end"]}


def questions(part):
    return [q for s in SURVEYS[part]["sections"] for q in s["questions"]]


def answer_columns(part):
    cols = []
    for q in questions(part):
        cols += [f"rank_{item['id']}" for item in q["items"]] if q["type"] == "rank" else [q["id"]]
    return cols


def per_round(part):
    return part in ("B", "log")


def columns(part):
    return (SESSION_COLUMNS + (ROUND_COLUMNS if per_round(part) else []) + answer_columns(part)
            + SCORES.get(part, []) + EXTRA.get(part, []))


def rounds(order):
    """[(round, position, letter)]: the practice round, then the order's rounds."""
    return [("practice", 0, PRACTICE_CONDITION)] + [(str(i + 1), i + 1, letter)
                                                    for i, letter in enumerate(ORDERS[order])]


def validate(part, answers):
    """(clean answers by column, {question id: what is wrong})."""
    clean, errors = {}, {}
    for q in questions(part):
        qid, kind = q["id"], q["type"]
        required = q.get("required", kind == "scale")
        if kind == "rank":
            given = answers.get(qid) or {}
            ranks = {}
            for item in q["items"]:
                try:
                    ranks[item["id"]] = int(given.get(item["id"]))
                except (TypeError, ValueError):
                    pass
            n = len(q["items"])
            if sorted(ranks.values()) != list(range(1, n + 1)):
                errors[qid] = f"Give each one a different number from 1 to {n}."
            for item in q["items"]:
                clean[f"rank_{item['id']}"] = ranks.get(item["id"], "")
            continue
        value = answers.get(qid)
        value = "" if value is None else str(value).strip()
        if not value:
            if required:
                errors[qid] = "Please answer this question."
            clean[qid] = ""
            continue
        if kind == "scale":
            try:
                number = int(value)
            except ValueError:
                number = None
            if number is None or not q["min"] <= number <= q["max"]:
                errors[qid] = f"Pick a number from {q['min']} to {q['max']}."
            clean[qid] = number if number is not None else ""
        elif kind == "number":
            try:
                number = float(value)
            except ValueError:
                number = None
            if number is None or number < q.get("min", float("-inf")):
                errors[qid] = "Enter a number."
            clean[qid] = "" if number is None else (int(number) if number.is_integer() else number)
        elif kind == "choice":
            if value not in q["options"]:
                errors[qid] = "Pick one of the options."
            clean[qid] = value
        else:
            clean[qid] = value[:2000]
    return clean, errors


def score(part, clean):
    """Part B: enjoyment = mean of E1–E7 with E3 and E7 reversed (8 − rating); feedback quality =
    mean of F1–F3. F4 (annoyance) and F5 (social presence) are reported on their own."""
    if part != "B":
        return {}
    reverse = {q["id"] for q in questions("B") if q.get("reverse")}
    enjoy = [8 - clean[f"E{i}"] if f"E{i}" in reverse else clean[f"E{i}"] for i in range(1, 8)]
    quality = [clean[f"F{i}"] for i in range(1, 4)]
    return {"enjoyment_score": round(sum(enjoy) / len(enjoy), 3),
            "feedback_quality": round(sum(quality) / len(quality), 3)}


class Session:
    """One participant: their ID, their counterbalancing order, and what has been submitted."""

    def __init__(self):
        self.participant, self.order, self.done = "", None, set()

    def start(self, participant, order):
        participant = re.sub(r"[^A-Za-z0-9_-]", "", str(participant))
        try:
            order = int(order)
        except (TypeError, ValueError):
            order = None
        if not participant:
            raise ValueError("Type a participant ID (letters, digits, - or _)")
        if order not in ORDERS:
            raise ValueError(f"Pick an order from 1 to {len(ORDERS)}")
        if (participant, order) != (self.participant, self.order):
            self.participant, self.order, self.done = participant, order, set()

    def round_info(self, round_id):
        for rid, position, letter in rounds(self.order):
            if rid == str(round_id):
                c = CONDITIONS[letter]
                return {"round": rid, "position": position, "condition_label": letter, "condition": c["name"]}
        raise ValueError(f"Unknown round {round_id!r}")

    def row(self, part, answers, round_id=None, extra=None):
        """Check a submission and build its row. Returns (row, errors)."""
        if not self.participant:
            raise ValueError("Start the session first: participant ID and order")
        if per_round(part) and part == "B" and str(round_id) == "practice":
            raise ValueError("Part B is not filled in after the practice round")
        clean, errors = validate(part, answers)
        if errors:
            return None, errors
        row = {"submitted_at": datetime.now().isoformat(timespec="seconds"),
               "participant": self.participant, "order": self.order}
        if per_round(part):
            row |= self.round_info(round_id)
        row |= clean | score(part, clean) | {k: v for k, v in (extra or {}).items() if k in EXTRA.get(part, [])}
        self.done.add(self.key(part, round_id))
        return row, {}

    @staticmethod
    def key(part, round_id=None):
        return f"{part}:{round_id}" if per_round(part) else part

    def to_dict(self):
        plan = []
        if self.order:
            for rid, position, letter in rounds(self.order):
                c = CONDITIONS[letter]
                plan.append({"round": rid, "position": position, "letter": letter, "name": c["name"],
                             "study": c["study"], "read_aloud": c["read_aloud"]})
        return {"participant": self.participant, "order": self.order, "plan": plan,
                "done": sorted(self.done)}


def definitions():
    """Everything the pages need to draw the forms and the researcher panel."""
    return {"surveys": SURVEYS, "orders": ORDERS, "conditions": CONDITIONS, "study_k": STUDY_K}
