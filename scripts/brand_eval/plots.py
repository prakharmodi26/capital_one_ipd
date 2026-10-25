# /// script
# requires-python = ">=3.12"
# dependencies = ["pandas>=2.2", "matplotlib>=3.9", "seaborn>=0.13", "numpy>=2.0"]
# ///
"""Charts of the brand-check evaluation so far (matplotlib and seaborn).

Reads the CSVs written by relevance.py and report.py and saves PNGs with no
photos in them, only numbers and file names:
  1_confusion.png        Capital One 32: verdict counts per method
  2_relevance.png        Phase 1: how well each candidate separates Do from Don't
  3_measurements.png     Do vs. Don't values of the measurements that have limits
  4_elements.png         Capital One 32: element statuses, Do vs. Don't
  5_edits.png            edited copies: share caught per edit and method
  6_unseen.png           unseen on-brand photos: verdicts per method
  7_verdict_grid.png     Capital One 32: every photo's verdict per method

Colors follow the dataviz reference palette: methods use the first three
categorical slots, verdicts and statuses use the reserved status colors with
text labels, and counts use a single blue ramp.

Run from the repo root:
  uv run scripts/brand_eval/plots.py
"""

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import seaborn as sns  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap  # noqa: E402

sys.path.insert(0, str(Path(__file__).parent))
import guideline as guideline_md  # noqa: E402
import policy  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).parent
WORK_DIR = REPO_ROOT / "data" / "brand_eval"
FIG_DIR = REPO_ROOT / "docs" / "research" / "experiments" / "figures" / "capital-one-eval"
GUIDELINE_MD = HERE / "guidelines" / "capital_one.md"
LABELS_CSV = HERE / "capone_labels.csv"

# Reference palette (dataviz skill, references/palette.md), light mode.
SURFACE, INK, INK_2, MUTED, GRID, AXIS = "#fcfcfb", "#0b0b0b", "#52514e", "#898781", "#e1e0d9", "#c3c2b7"
SERIES = ["#2a78d6", "#eb6834", "#1baf7a"]  # categorical slots 1-3, validated all-pairs
GOOD, WARNING, CRITICAL = "#0ca30c", "#fab219", "#d03b3b"
BLUE_RAMP = ["#cde2fb", "#9ec5f4", "#6da7ec", "#3987e5", "#256abf", "#184f95", "#0d366b"]

METHODS = ["code only", "qwen + rules only", "full pipeline"]
METHOD_COLOR = dict(zip(METHODS, SERIES))
VERDICTS = [policy.ALIGNED, policy.REVIEW, policy.NOT_ALIGNED]
VERDICT_COLOR = {policy.ALIGNED: GOOD, policy.REVIEW: WARNING, policy.NOT_ALIGNED: CRITICAL}
STATUS_COLOR = {"pass": GOOD, "unclear": WARNING, "fail": CRITICAL}
MAIN_GROUP = "Capital One 32 (fit)"


def style() -> None:
    plt.rcParams.update({
        "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE,
        "font.family": "sans-serif", "font.sans-serif": ["Segoe UI", "Arial", "DejaVu Sans"], "font.size": 10,
        "text.color": INK, "axes.labelcolor": INK_2, "axes.titlecolor": INK, "axes.titlesize": 11,
        "axes.titleweight": "semibold", "axes.titlelocation": "left",
        "xtick.color": MUTED, "ytick.color": INK_2, "axes.edgecolor": AXIS, "axes.linewidth": 0.8,
        "axes.spines.top": False, "axes.spines.right": False,
        "axes.grid": False, "grid.color": GRID, "grid.linewidth": 0.8, "grid.linestyle": "-",
        "legend.frameon": False, "legend.fontsize": 9,
    })


def save(fig, name: str, note: str) -> None:
    fig.text(0.01, -0.04, note, fontsize=8, color=MUTED, ha="left", va="top")  # below the axes; bbox="tight" keeps it
    fig.savefig(FIG_DIR / name, dpi=160, bbox_inches="tight")
    plt.close(fig)
    print(f"wrote {name}")


def confusion(rows: pd.DataFrame) -> None:
    main = rows[(rows["group"] == MAIN_GROUP) & (rows["repeat"] == 1)]
    cmap = LinearSegmentedColormap.from_list("blue", ["#f4f8fd"] + BLUE_RAMP)
    fig, axes = plt.subplots(1, 3, figsize=(11, 3.2), sharey=True)
    for ax, method in zip(axes, METHODS):
        sub = main[main["method"] == method]
        counts = pd.crosstab(sub["truth"], sub["verdict"]).reindex(index=["Do", "Don't"], columns=VERDICTS, fill_value=0)
        sns.heatmap(counts, ax=ax, cmap=cmap, vmin=0, vmax=15, cbar=False, annot=True, fmt="d",
                    linewidths=2, linecolor=SURFACE, annot_kws={"fontsize": 12})
        for text, value in zip(ax.texts, counts.to_numpy().ravel()):
            text.set_color("white" if value >= 8 else INK)
        approvals = counts.loc["Don't", policy.ALIGNED]
        rejections = counts.loc["Do", policy.NOT_ALIGNED]
        ax.set_title(f"{method}\nDon'ts approved: {approvals}   Dos rejected: {rejections}", fontsize=10)
        ax.set_xlabel("")
        ax.set_ylabel("" if method != METHODS[0] else "Capital One label")
        ax.tick_params(length=0)
        ax.set_yticklabels(["Do (15)", "Don't (17)"], rotation=0)
    fig.suptitle("Capital One's 32 Do/Don't photos: verdict counts per method", x=0.01, y=1.1, ha="left", fontweight="semibold")
    save(fig, "1_confusion.png", "Fit accuracy: the default limits were chosen on these photos. One result per photo (repeats were identical).")


def relevance() -> None:
    table = pd.read_csv(WORK_DIR / "relevance.csv").sort_values("auc")
    kind_color = {"qwen appeal score": SERIES[0], "code measurement": SERIES[1]}
    fig, ax = plt.subplots(figsize=(8, 6))
    y = np.arange(len(table))
    ax.axvline(0.5, color=AXIS, linewidth=1)
    ax.axvline(0.7, color=MUTED, linewidth=1)
    ax.text(0.5, -1.1, "chance", color=MUTED, fontsize=8, ha="center", va="top")
    ax.text(0.7, -1.1, "relevance bar (0.70)", color=MUTED, fontsize=8, ha="center", va="top")
    ax.set_ylim(-1.6, len(table) - 0.5)
    for kind, color in kind_color.items():
        mask = (table["kind"] == kind).to_numpy()
        ax.hlines(y[mask], table["auc_low"][mask], table["auc_high"][mask], color=color, linewidth=2, alpha=0.45)
        ax.scatter(table["auc"][mask], y[mask], s=48, color=color, edgecolor=SURFACE, linewidth=2, zorder=3, label=kind)
    labels = [c + ("  (relevant)" if r else "") for c, r in zip(table["candidate"], table["relevant"])]
    ax.set_yticks(y, labels)
    ax.set_xlim(0.2, 0.95)
    ax.set_xlabel("AUC: chance a Do photo scores better than a Don't photo (dot = estimate, bar = 95% range)")
    ax.tick_params(axis="y", length=0)
    ax.legend(loc="lower right")
    ax.set_title("Phase 1: generic appeal scores barely separate Do from Don't")
    save(fig, "2_relevance.png", "32 photos (15 Do, 17 Don't). 'Relevant' also counts the within-pair test (2 lighting pairs).")


def measurements(guideline) -> None:
    meas = pd.read_csv(WORK_DIR / "measurements.csv")
    labels = pd.read_csv(LABELS_CSV, dtype=str).fillna("")
    labels["stem"] = labels["file"].map(lambda f: Path(f).stem)
    meas = meas.merge(labels[["stem", "truth"]], on="stem")
    meas["label"] = meas["truth"].map({"compliant": "Do", "noncompliant": "Don't"})
    limits = {l.measurement: l for ls in policy.effective_limits(guideline).values() for l in ls}
    names = list(limits)
    fig, axes = plt.subplots(len(names), 1, figsize=(8, 1.9 * len(names)))
    for ax, name in zip(np.atleast_1d(axes), names):
        sns.stripplot(data=meas, x=name, y="label", hue="label", order=["Do", "Don't"], hue_order=["Do", "Don't"],
                      palette=[SERIES[0], SERIES[1]], size=7, jitter=0.18, edgecolor=SURFACE, linewidth=1.5,
                      legend=False, ax=ax)
        limit = limits[name]
        ax.axvline(limit.fail, color=INK_2, linewidth=1.2)
        ax.text(limit.fail, -0.55, f" limit: fail {limit.direction} {limit.fail:g}", color=INK_2, fontsize=8, va="bottom")
        ax.set_ylabel("")
        ax.set_xlabel(name)
        ax.tick_params(axis="y", length=0)
        ax.grid(axis="x")
    fig.suptitle("Default non-LLM limits: Do vs. Don't values on Capital One's photos", x=0.01, ha="left", fontweight="semibold")
    fig.tight_layout()
    save(fig, "3_measurements.png", "Each dot is one photo. The limits were fitted on these same photos.")


def elements(rows: pd.DataFrame, guideline) -> None:
    records = rows[(rows["group"] == MAIN_GROUP) & (rows["method"] == "full pipeline") & (rows["repeat"] == 1)]
    ids = [e.id for e in guideline.elements]
    data = []
    for _, r in records.iterrows():
        failed = set(filter(None, str(r["failed"]).split(", "))) if pd.notna(r["failed"]) else set()
        unclear = set(filter(None, str(r["unclear"]).split(", "))) if pd.notna(r["unclear"]) else set()
        for element in ids:
            status = "fail" if element in failed else "unclear" if element in unclear else "pass"
            data.append({"element": element, "truth": r["truth"], "status": status})
    table = pd.DataFrame(data).groupby(["truth", "element", "status"]).size().unstack(fill_value=0)
    fig, axes = plt.subplots(1, 2, figsize=(11, 5.2), sharey=True)
    for ax, truth in zip(axes, ["Do", "Don't"]):
        part = table.loc[truth].reindex(index=ids[::-1], columns=["pass", "unclear", "fail"], fill_value=0)
        left = np.zeros(len(part))
        for status in ["fail", "unclear", "pass"]:
            ax.barh(part.index, part[status], left=left, color=STATUS_COLOR[status], height=0.7,
                    edgecolor=SURFACE, linewidth=2, label=status)
            left += part[status].to_numpy()
        ax.set_title(f"{truth} photos ({int(part.sum(axis=1).iloc[0])})")
        ax.set_xlabel("photos")
        ax.tick_params(axis="y", length=0)
    axes[1].legend(loc="upper left", bbox_to_anchor=(1.02, 1), title="status (after cross-checks)")
    fig.suptitle("Capital One 32: which elements fail, full pipeline", x=0.01, ha="left", fontweight="semibold")
    fig.tight_layout()
    save(fig, "4_elements.png", "Unclear includes conflicts between Qwen and a measurement limit. Fit accuracy.")


def edits() -> None:
    table = pd.read_csv(WORK_DIR / "edits.csv")
    if table.empty:
        return
    groups = ["edited unseen photos", "edited Capital One Do photos"]
    order = table[(table["group"] == groups[0]) & (table["method"] == "full pipeline")].sort_values("caught")["edit"].tolist()
    fig, axes = plt.subplots(1, 2, figsize=(12, 5), sharey=True)
    for ax, group in zip(axes, groups):
        part = table[table["group"] == group]
        y = np.arange(len(order))
        for i, method in enumerate(METHODS):
            values = part[part["method"] == method].set_index("edit").reindex(order)["caught"]
            ax.barh(y + (1 - i) * 0.26, values, height=0.24, color=METHOD_COLOR[method], label=method)
        ax.set_yticks(y, order)
        ax.set_xlim(0, 1)
        ax.xaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1))
        n = int(part["photos"].max()) if len(part) else 0
        ax.set_title(f"{group} ({n} per edit)")
        ax.set_xlabel("caught (needs review or not aligned)")
        ax.grid(axis="x")
        ax.tick_params(axis="y", length=0)
    axes[0].legend(loc="lower right")
    fig.suptitle("Edited copies that break one rule on purpose: share caught", x=0.01, ha="left", fontweight="semibold")
    fig.tight_layout()
    save(fig, "5_edits.png", "Each edit breaks one known rule. The default limits were fitted on the Capital One Do bases (right).")


def unseen(rows: pd.DataFrame) -> None:
    part = rows[rows["group"] == "unseen on-brand photos"]
    if part.empty:
        return
    shares = pd.crosstab(part["method"], part["verdict"], normalize="index").reindex(index=METHODS[::-1], columns=VERDICTS, fill_value=0)
    fig, ax = plt.subplots(figsize=(8, 2.6))
    left = np.zeros(len(shares))
    for verdict in VERDICTS:
        ax.barh(shares.index, shares[verdict], left=left, color=VERDICT_COLOR[verdict], height=0.6,
                edgecolor=SURFACE, linewidth=2, label=verdict)
        for y, (l, w) in enumerate(zip(left, shares[verdict])):
            if w >= 0.08:
                ax.text(l + w / 2, y, f"{w:.0%}", ha="center", va="center", fontsize=9,
                        color="white" if verdict != policy.REVIEW else INK)
        left += shares[verdict].to_numpy()
    ax.set_xlim(0, 1)
    ax.xaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1))
    ax.tick_params(axis="y", length=0)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.25), ncol=3)
    n = part["stem"].nunique()
    ax.set_title(f"{n} unseen on-brand Capital One photos: all should be aligned")
    save(fig, "6_unseen.png", "Photos from Capital One's gallery and photo-type grids, never used to fit anything.")


def verdict_grid(rows: pd.DataFrame) -> None:
    main = rows[(rows["group"] == MAIN_GROUP) & (rows["repeat"] == 1) & rows["method"].isin(METHODS)]
    grid = main.pivot_table(index=["truth", "stem"], columns="method", values="verdict", aggfunc="first")[METHODS]
    codes = {v: i for i, v in enumerate(VERDICTS)}
    letters = {policy.ALIGNED: "A", policy.REVIEW: "R", policy.NOT_ALIGNED: "N"}
    fig, ax = plt.subplots(figsize=(6.5, 10))
    cmap = matplotlib.colors.ListedColormap([VERDICT_COLOR[v] for v in VERDICTS])
    ax.imshow(grid.replace(codes).to_numpy(dtype=float), cmap=cmap, vmin=-0.5, vmax=2.5, aspect="auto")
    for (i, j), v in np.ndenumerate(grid.to_numpy()):
        ax.text(j, i, letters[v], ha="center", va="center", fontsize=8, color=INK if v == policy.REVIEW else "white")
    ax.set_xticks(range(len(METHODS)), METHODS)
    ax.xaxis.tick_top()
    ax.set_yticks(range(len(grid)), [f"{t}  {s.replace('il-std-ph-', '').replace('webimage-', '')}" for t, s in grid.index])
    ax.tick_params(length=0)
    for spine in ax.spines.values():
        spine.set_visible(False)
    split = (grid.index.get_level_values(0) == "Do").sum() - 0.5
    ax.axhline(split, color=SURFACE, linewidth=4)
    handles = [matplotlib.patches.Patch(color=VERDICT_COLOR[v], label=f"{letters[v]} = {v}") for v in VERDICTS]
    ax.legend(handles=handles, loc="upper center", bbox_to_anchor=(0.5, -0.01), ncol=3)
    ax.set_title("Capital One 32: verdict per photo and method\n", loc="left")
    save(fig, "7_verdict_grid.png", "Do photos on top, Don'ts below. Fit accuracy.")


def main() -> None:
    style()
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    guideline = guideline_md.load(GUIDELINE_MD)
    rows = pd.read_csv(WORK_DIR / "photo_results.csv")
    confusion(rows)
    relevance()
    measurements(guideline)
    elements(rows, guideline)
    edits()
    unseen(rows)
    verdict_grid(rows)
    print(f"\nFigures in {FIG_DIR}")


if __name__ == "__main__":
    main()
