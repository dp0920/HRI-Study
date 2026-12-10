"""Prints the study's statistics and writes its figures to figures/results_*.pdf (run: python analysis/plots.py)."""
import csv
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker
import numpy as np
from scipy import stats

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "figures"
CONDITIONS = ["Baseline", "Haptic", "Audio"]
LETTER = {"A": "Haptic", "B": "Audio", "C": "Baseline"}
FROM_LOG = {"baseline": "Baseline", "haptic": "Haptic", "audio": "Audio"}
COLOR = {"Baseline": "#8a8a8a", "Haptic": "#257de0", "Audio": "#f47230"}
INK, INK_2, GRID = "#191919", "#666666", "#e6e6e6"
ENJOY = ["E1", "E2", "E3", "E6", "E7"]          # the enjoyment items that don't mention the feedback
REVERSED = {"E3", "E7"}

plt.rcParams.update({
    "font.size": 9, "axes.edgecolor": INK_2, "axes.labelcolor": INK, "xtick.color": INK_2,
    "ytick.color": INK_2, "text.color": INK, "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "axes.grid.axis": "y", "grid.color": GRID, "grid.linewidth": 0.8,
    "axes.axisbelow": True, "savefig.bbox": "tight", "savefig.dpi": 200,
})


def read(name):
    with open(ROOT / "results" / name, newline="") as f:
        return list(csv.DictReader(f))


def part_b():
    """{participant: {condition: row}}, only participants with all three rounds and the final questionnaire."""
    by, final = {}, {row["participant"] for row in read("part_c.csv")}
    for row in read("part_b.csv"):
        by.setdefault(row["participant"], {})[row["condition"].replace("None", "Baseline")] = row
    return {p: r for p, r in by.items() if set(r) == set(CONDITIONS) and p in final}


def enjoyment(row):
    return np.mean([8 - int(row[q]) if q in REVERSED else int(row[q]) for q in ENJOY])


def bumps():
    """{participant: {condition: (bumps, seconds, reached_exit)}} from logs/, the last trial of each condition."""
    out = {}
    for path in sorted((ROOT / "logs").glob("P2026*.csv")):
        with open(path, newline="") as f:
            for row in csv.DictReader(f):
                if row["event"] == "trial_end" and row["condition"] in FROM_LOG:
                    reason, n = row["note"].split("; ")
                    out.setdefault(row["participant"], {})[FROM_LOG[row["condition"]]] = (
                        int(n.split()[0]), float(row["t"]), reason == "exit")
    return {p: r for p, r in out.items() if set(r) == set(CONDITIONS)}


def paired(ax, values, title, ylabel, ylim=None):
    """One gray line per participant across the conditions, and each condition's median as a bar."""
    x = np.arange(len(CONDITIONS))
    rng = np.random.default_rng(1)
    for v in values:
        jitter = rng.uniform(-0.06, 0.06)
        ax.plot(x + jitter, v, color="#c8c8c8", linewidth=1, zorder=1)
        ax.scatter(x + jitter, v, s=14, color=[COLOR[c] for c in CONDITIONS], edgecolor="white",
                   linewidth=0.8, zorder=2)
    med = np.median(values, axis=0)
    for i, m in enumerate(med):
        ax.plot([i - 0.25, i + 0.25], [m, m], color=INK, linewidth=2, solid_capstyle="round", zorder=3)
        ax.annotate(f"{m:.3g}", (i + 0.27, m), va="center", fontsize=8, color=INK)
    ax.set_xticks(x, CONDITIONS)
    ax.set_xlim(-0.5, len(CONDITIONS) - 0.4)
    ax.set_title(title, loc="left", fontsize=9, fontweight="bold")
    ax.set_ylabel(ylabel)
    if ylim:
        ax.set_ylim(*ylim)


def holm(ps):
    """Holm-Bonferroni adjusted p-values, in the given order."""
    order, out, running = np.argsort(ps), [0.0] * len(ps), 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, ps[i] * (len(ps) - rank)))
        out[i] = running
    return out


def wilcoxon(d):
    """(p, matched-pairs rank-biserial r) for paired differences d; r > 0 means the first is higher."""
    d = np.asarray(d, float)
    d = d[d != 0]
    if not len(d):
        return 1.0, 0.0
    ranks = stats.rankdata(np.abs(d))
    r = (ranks[d > 0].sum() - ranks[d < 0].sum()) / ranks.sum()
    return stats.wilcoxon(d).pvalue, r


def iqr(v):
    q1, q2, q3 = np.percentile(v, [25, 50, 75])
    return f"{q2:.3g} [{q1:.3g}, {q3:.3g}]"


def test(name, values):
    """Friedman across the three conditions, then Wilcoxon for each pair (Holm-corrected)."""
    values = np.asarray(values, float)
    chi, p = stats.friedmanchisquare(*values.T)
    w = chi / (len(values) * (len(CONDITIONS) - 1))
    print(f"\n{name} (n={len(values)}): median [IQR] " + ", ".join(
        f"{c} {iqr(values[:, i])}" for i, c in enumerate(CONDITIONS))
          + f"\n  Friedman chi2(2)={chi:.2f}, p={p:.3f}, Kendall's W={w:.2f}")
    pairs = [(1, 2), (1, 0), (2, 0)]
    res = [wilcoxon(values[:, a] - values[:, b]) for a, b in pairs]
    for (a, b), (p_raw, r), p_holm in zip(pairs, res, holm([x[0] for x in res])):
        print(f"  {CONDITIONS[a]} vs {CONDITIONS[b]}: Wilcoxon p={p_raw:.3f}, Holm p={p_holm:.3f}, r={r:.2f}")


def ratings(b):
    rows = list(b.values())
    enjoy = [[enjoyment(r[c]) for c in CONDITIONS] for r in rows]
    overall = [[int(r[c]["O1"]) for c in CONDITIONS] for r in rows]
    demand = [[int(r[c]["O2"]) for c in CONDITIONS] for r in rows]
    fig, axes = plt.subplots(1, 3, figsize=(7.2, 2.6))
    paired(axes[0], enjoy, "Enjoyment score", "Mean of E1–E3, E6, E7 (1–7)", (1, 7.3))
    paired(axes[1], overall, "Overall enjoyment", "Rating (0–10)", (0, 10.4))
    paired(axes[2], demand, "Mental demand", "Rating (1–7)", (1, 7.3))
    fig.text(0, -0.04, f"n = {len(rows)} participants; lines join one participant's rounds, black bars are medians.",
             fontsize=7.5, color=INK_2)
    fig.tight_layout()
    fig.savefig(OUT / "results_ratings.pdf")
    test("Enjoyment score", enjoy)
    test("Overall enjoyment (O1)", overall)
    test("Mental demand (O2)", demand)
    return fig


def feedback(b):
    """The five feedback items, haptic vs audio: mean with a 95% bootstrap interval."""
    items = {"F1": "Noticed it every time", "F2": "Easy to understand", "F3": "Helped avoid walls",
             "F4": "Annoying", "F5": "Robot felt reactive"}
    rng = np.random.default_rng(0)
    fig, ax = plt.subplots(figsize=(4.2, 2.6))
    y = np.arange(len(items))[::-1]
    print(f"\nFeedback items, haptic vs audio (n={len(b)}):")
    for k, cond in enumerate(["Haptic", "Audio"]):
        for yi, q in zip(y, items):
            v = np.array([int(r[cond][q]) for r in b.values()])
            boot = rng.choice(v, (5000, len(v))).mean(axis=1)
            lo, hi = np.percentile(boot, [2.5, 97.5])
            off = 0.13 if k == 0 else -0.13
            ax.plot([lo, hi], [yi + off] * 2, color=COLOR[cond], linewidth=2, solid_capstyle="round")
            ax.scatter(v.mean(), yi + off, s=36, color=COLOR[cond], edgecolor="white", linewidth=1.5,
                       zorder=3, label=cond if yi == y[0] else None)
    res = {}
    for q in items:
        h = [int(r["Haptic"][q]) for r in b.values()]
        a = [int(r["Audio"][q]) for r in b.values()]
        res[q] = (h, a, *wilcoxon(np.subtract(h, a)))
    for q, p_holm in zip(res, holm([v[2] for v in res.values()])):
        h, a, p, r = res[q]
        print(f"  {q} {items[q]}: haptic {iqr(h)} (mean {np.mean(h):.2f}), audio {iqr(a)} (mean {np.mean(a):.2f}),"
              f" Wilcoxon p={p:.3f}, Holm p={p_holm:.3f}, r={r:.2f}")
    fq = {c: [np.mean([int(r[c][q]) for q in ("F1", "F2", "F3")]) for r in b.values()] for c in ("Haptic", "Audio")}
    p, r = wilcoxon(np.subtract(fq["Haptic"], fq["Audio"]))
    print(f"  Feedback quality (mean F1-F3): haptic {iqr(fq['Haptic'])}, audio {iqr(fq['Audio'])},"
          f" Wilcoxon p={p:.3f}, r={r:.2f}")
    ax.axvline(4, color=INK_2, linewidth=0.8, linestyle=(0, (2, 2)))
    ax.set_yticks(y, list(items.values()))
    ax.set_xlim(1, 7)
    ax.set_xticks(range(1, 8))
    ax.set_xlabel("Agreement (1 strongly disagree – 7 strongly agree); mean and 95% interval")
    ax.grid(axis="x", color=GRID)
    ax.grid(axis="y", visible=False)
    ax.legend(frameon=False, ncol=2, loc="lower center", bbox_to_anchor=(0.5, 1.0), fontsize=8)
    ax.set_title(f"The feedback itself (n = {len(b)})", loc="left", fontsize=9, fontweight="bold", pad=18)
    fig.tight_layout()
    fig.savefig(OUT / "results_feedback.pdf")
    return fig


def preferences():
    rows = read("part_c.csv")
    fig, axes = plt.subplots(1, 2, figsize=(7.2, 2.4), gridspec_kw={"width_ratios": [1.3, 1]})
    shades = ["#0a4fa3", "#6aa6ec", "#cfe2f9"]     # 1st to 3rd: one hue, dark to light
    ranks = {c: [0, 0, 0] for c in CONDITIONS}
    for r in rows:
        for letter, cond in LETTER.items():
            ranks[cond][int(r[f"rank_{letter}"]) - 1] += 1
    ax = axes[0]
    y = np.arange(len(CONDITIONS))[::-1]
    for yi, cond in zip(y, CONDITIONS):
        left = 0
        for k, n in enumerate(ranks[cond]):
            if n:
                ax.barh(yi, n - 0.08, left=left + 0.04, height=0.6, color=shades[k],
                        label=["Ranked 1st", "2nd", "3rd"][k] if yi == y[0] else None)
                ax.text(left + n / 2, yi, str(n), ha="center", va="center", fontsize=8,
                        color="white" if k == 0 else INK)
            left += n
    ax.set_yticks(y, CONDITIONS)
    ax.set_xlim(0, len(rows))
    ax.set_xlabel("Participants")
    ax.grid(axis="x", color=GRID)
    ax.grid(axis="y", visible=False)
    ax.legend(frameon=False, ncol=3, loc="lower center", bbox_to_anchor=(0.5, 1.0), fontsize=7.5)
    ax.set_title("Enjoyment ranking", loc="left", fontsize=9, fontweight="bold", pad=18)

    ax = axes[1]
    questions = {"one_more": "Would pick for\none more maze", "most_helpful": "Helped most to\navoid walls"}
    x = np.arange(len(questions))
    width = 0.26
    for k, cond in enumerate(CONDITIONS):
        letter = next(l for l, c in LETTER.items() if c == cond)
        counts = [sum(r[q] == letter for r in rows) for q in questions]
        bars = ax.bar(x + (k - 1) * width, counts, width - 0.04, color=COLOR[cond], label=cond)
        ax.bar_label(bars, fontsize=7.5, color=INK, padding=1)
    ax.set_xticks(x, list(questions.values()))
    ax.set_ylabel("Participants")
    ax.set_ylim(0, len(rows))
    ax.yaxis.set_major_locator(matplotlib.ticker.MaxNLocator(integer=True))
    ax.legend(frameon=False, ncol=3, loc="lower center", bbox_to_anchor=(0.5, 1.0), fontsize=7.5)
    ax.set_title("Choices", loc="left", fontsize=9, fontweight="bold", pad=18)
    fig.text(0, -0.06, f"n = {len(rows)} participants.", fontsize=7.5, color=INK_2)
    fig.tight_layout()
    fig.savefig(OUT / "results_preferences.pdf")
    print(f"\nRanking (n={len(rows)}): " + "; ".join(f"{c} 1st/2nd/3rd = {ranks[c]}" for c in CONDITIONS))
    mean_rank = {c: sum((k + 1) * n for k, n in enumerate(ranks[c])) / len(rows) for c in CONDITIONS}
    print("  mean rank: " + ", ".join(f"{c} {m:.2f}" for c, m in mean_rank.items()))
    by_letter = {cond: letter for letter, cond in LETTER.items()}
    test("Enjoyment rank (1 = most enjoyable)", [[int(r[f"rank_{by_letter[c]}"]) for c in CONDITIONS] for r in rows])
    for q in ("one_more", "most_helpful"):
        counts = [sum(r[q] == by_letter[c] for r in rows) for c in CONDITIONS]
        print(f"  {q}: " + ", ".join(f"{c} {n}" for c, n in zip(CONDITIONS, counts))
              + f"; exact test against equal shares p={exact_uniform(counts):.4f}")
    return fig


def performance(logs, b):
    have = sorted(set(logs) & set(b))
    counts = [[logs[p][c][0] for c in CONDITIONS] for p in have]
    secs = [[logs[p][c][1] for c in CONDITIONS] for p in have]
    fig, axes = plt.subplots(1, 2, figsize=(5.4, 2.6))
    paired(axes[0], counts, "Bumps per trial", "Bumps", (0, max(map(max, counts)) + 1))
    axes[0].yaxis.set_major_locator(matplotlib.ticker.MaxNLocator(integer=True))
    paired(axes[1], secs, "Trial time", "Seconds (60 = timed out)", (0, 63))
    fig.text(0, -0.04, f"n = {len(have)} participants.", fontsize=7.5, color=INK_2)
    fig.tight_layout()
    fig.savefig(OUT / "results_performance.pdf")
    test("Bumps per trial", counts)
    done = {c: sum(logs[p][c][2] for p in have) for c in CONDITIONS}
    print("  reached the exit: " + ", ".join(f"{c} {n}/{len(have)}" for c, n in done.items()))
    print(f"  Cochran's Q for reaching the exit: Q={cochran_q([[logs[p][c][2] for c in CONDITIONS] for p in have]):.2f}"
          f" (p={stats.chi2.sf(cochran_q([[logs[p][c][2] for c in CONDITIONS] for p in have]), 2):.3f})")
    test("Trial time (s)", secs)
    return fig


def exact_uniform(counts):
    """Exact multinomial test of the counts against equal shares: P(an outcome no more likely than this)."""
    n, k = sum(counts), len(counts)
    def prob(c):
        return stats.multinomial.pmf(c, n, [1 / k] * k)
    p_obs = prob(counts)
    total = 0.0
    for a in range(n + 1):
        for b_ in range(n - a + 1):
            p = prob([a, b_, n - a - b_])
            if p <= p_obs * (1 + 1e-9):
                total += p
    return total


def cochran_q(x):
    """Cochran's Q for a participants x conditions table of 0/1."""
    x = np.asarray(x, int)
    k, col, row = x.shape[1], x.sum(axis=0), x.sum(axis=1)
    denom = k * row.sum() - (row ** 2).sum()
    return 0.0 if denom == 0 else (k - 1) * (k * (col ** 2).sum() - row.sum() ** 2) / denom


def order_effects(b, logs):
    """Haptic-minus-audio differences, compared between the two orders (Mann-Whitney U)."""
    order = {p: r["Haptic"]["order"] for p, r in b.items()}
    measures = {"overall enjoyment": lambda p, c: int(b[p][c]["O1"]),
                "enjoyment score": lambda p, c: enjoyment(b[p][c])}
    if logs:
        measures["bumps"] = lambda p, c: logs[p][c][0]
    print("\nOrder effects (haptic - audio, order 1 = haptic second vs order 2 = audio second):")
    for name, get in measures.items():
        ps = [p for p in b if name != "bumps" or p in logs]
        groups = [[get(p, "Haptic") - get(p, "Audio") for p in ps if order[p] == o] for o in ("1", "2")]
        u = stats.mannwhitneyu(*groups)
        print(f"  {name}: order 1 median {np.median(groups[0]):.3g} (n={len(groups[0])}), order 2 median"
              f" {np.median(groups[1]):.3g} (n={len(groups[1])}); U={u.statistic:.1f}, p={u.pvalue:.3f}")


def demographics(b):
    rows = [r for r in read("part_a.csv") if r["participant"] in b]
    print(f"\nParticipants (n={len(rows)} with all three rounds and Part C):")
    for q in ("age", "gender", "hearing", "touch", "games", "rc", "social_robot"):
        counts = {}
        for r in rows:
            v = r[q].strip().lower() or "no answer"
            v = {"m": "male", "f": "female"}.get(v, v)
            counts[v] = counts.get(v, 0) + 1
        print(f"  {q}: " + ", ".join(f"{k} {n}" for k, n in sorted(counts.items(), key=lambda kv: -kv[1])))
    print(f"  attitude toward robots (1-7): {iqr([int(r['robots']) for r in rows])}")
    print("  orders: " + ", ".join(f"order {o} {sum(r['order'] == o for r in rows)}" for o in ("1", "2")))


def main():
    preview = Path(sys.argv[1]) if len(sys.argv) > 1 else None   # optional folder for PNG previews
    b = part_b()
    figs = {"ratings": ratings(b), "feedback": feedback(b), "preferences": preferences()}
    logs = bumps()
    if logs:
        figs["performance"] = performance(logs, b)
    order_effects(b, logs)
    demographics(b)
    missing = sorted(set(b) - set(logs))
    if missing:
        print(f"\nNo trial log for {len(missing)} participants: {', '.join(missing)}")
    if preview:
        for name, fig in figs.items():
            fig.savefig(preview / f"results_{name}.png")
    print(f"\nFigures saved in {OUT}")


main()
