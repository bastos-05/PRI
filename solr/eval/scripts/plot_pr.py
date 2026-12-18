#!/usr/bin/env python3

import sys

import matplotlib.pyplot as plt
import numpy as np

REPORT_STYLE = {
    "font.family": "DejaVu Sans", "font.size": 9,
    "axes.labelsize": 9, "legend.fontsize": 8,
    "pdf.fonttype": 42, "ps.fonttype": 42,
    "axes.spines.top": False, "axes.spines.right": False,
    "savefig.dpi": 300,
}


def save_figure(fig, output, name):
    for extension in ("pdf", "png"):
        fig.savefig(output / f"{name}.{extension}",
                    metadata={"Creator": "Wikipedia Disaster Search evaluation",
                              "CreationDate": None, "ModDate": None}
                    if extension == "pdf" else None)
    plt.close(fig)


def plot_assessments(assessments, configurations, queries, output, depth=20):
    """One-column heatmap retains every rank, grouped by query and run."""
    from matplotlib.colors import ListedColormap
    from matplotlib.patches import Patch, Rectangle

    plt.switch_backend("Agg")
    lookup = {(r["configuration"], r["query"]): r["sequence"] for r in assessments}
    codes = {"N": 0, "R": 1, "U": 2}
    colors = ["#eeeeee", "#21618c", "#efb366"]
    sequences = [lookup[config, query] for query in queries for config in configurations]
    values = np.array([[codes[s] for s in sequence] for sequence in sequences])
    # One report column; fixed row height keeps newly discovered runs legible.
    height = .65 + .13 * len(sequences)
    label_width = max(map(len, configurations)) * .055 + .23
    width = 3.4 if label_width <= .65 else 7
    with plt.rc_context(REPORT_STYLE):
        fig, ax = plt.subplots(figsize=(width, height))
        ax.imshow(values, cmap=ListedColormap(colors), vmin=0, vmax=2,
                  interpolation="nearest", aspect="auto")
        # U also has a hatch, so all three statuses remain distinct in print.
        for y, sequence in enumerate(sequences):
            for x, status in enumerate(sequence):
                if status == "U":
                    ax.add_patch(Rectangle((x - .5, y - .5), 1, 1,
                                           facecolor="none", edgecolor="#694400",
                                           hatch="///", linewidth=0))
        ax.set_yticks(range(len(sequences)), configurations * len(queries), fontsize=8)
        ax.set_xticks(range(depth), range(1, depth + 1), fontsize=7)
        ax.tick_params(axis="both", which="both", length=0)
        ax.set_xticks(np.arange(-.5, depth, 1), minor=True)
        ax.set_yticks(np.arange(-.5, len(sequences), 1), minor=True)
        ax.grid(which="minor", color="white", linewidth=.4)
        for boundary in (4.5, 9.5, 14.5):
            ax.axvline(boundary, color="white", linewidth=1)
        # Reserve a separate query-label column, avoiding repeated query text.
        for i, query in enumerate(queries):
            center = i * len(configurations) + (len(configurations) - 1) / 2
            ax.annotate(f"Q{query}", xy=(0, center), xycoords=ax.get_yaxis_transform(),
                        xytext=(-label_width * 72, 0), textcoords="offset points",
                        rotation=90, ha="center", va="center", fontsize=8, fontweight="bold")
            if i:
                ax.axhline(i * len(configurations) - .5, color="white", linewidth=2.5)
        for spine in ax.spines.values():
            spine.set_visible(False)
        fig.legend(handles=[Patch(facecolor=colors[1], label="R Relevant"),
                            Patch(facecolor=colors[0], edgecolor="#999999", label="N Non-relevant"),
                            Patch(facecolor=colors[2], edgecolor="#694400", hatch="///", label="U Unjudged")],
                   loc="upper center", ncol=3, frameon=False, handlelength=1,
                   columnspacing=.9, fontsize=7)
        ax.set_xlabel("Ranking position", fontsize=8, labelpad=3)
        fig.subplots_adjust(left=(label_width + .15) / width, right=.985,
                            bottom=.34 / height, top=1 - .27 / height)
        save_figure(fig, output, "relevance_heatmap")


def main(trec_eval_stdout: str):

    # preprocessing - obtain results for each query
    results = {x: {} for x in set([x.split()[1] for x in trec_eval_stdout])}

    for metric in trec_eval_stdout:
        (name, query_id, value) = metric.split()
        results[query_id][name] = value

    del results["all"]  # discard aggregated results

    for query_id, metrics in results.items():

        # Obtain interpolated precision and recall
        recall = np.arange(0, 1.1, 0.1)

        pr_keys = [f"iprec_at_recall_{k:.2f}" for k in recall]
        iprecision = np.array([float(metrics[k]) for k in pr_keys])

        # Obtain Average Precision (AP)
        ap_score = float(metrics["map"])
        p_10 = float(metrics["P_10"])

        # Obtain the Area Under Curve (AUC) estimate
        auc_score = float(metrics["11pt_avg"])

        line_kwargs = {
            "drawstyle": "steps-post",
            "label": f"Q{query_id}: AP={ap_score:.3f}, AUC={auc_score:.3f}, P@10={p_10:.3f}",
            "linewidth": 2,
            "markersize": 10,
        }

        # Plot the 11-point interpolated precision-recall curve
        plt.plot(recall, iprecision, **line_kwargs)

    # Keep the title as "Precision-Recall Curve"
    plt.title("Precision-Recall Curve")

    # Customize plot appearance
    axis_kwargs = {
        "fontsize": 9,
        "verticalalignment": "baseline",
        "style": "italic",
    }

    plt.xlabel("Recall", fontdict=axis_kwargs)
    plt.ylabel("Precision", fontdict=axis_kwargs)
    plt.xlim(-0.005, 1.005)
    plt.ylim(-0.005, 1.005)
    plt.legend(loc="lower left", prop={"size": 10}, )
    plt.grid(True)
    plt.grid(linestyle='--', linewidth=0.5)
    plt.tight_layout()

    # Show the PR curve
    plt.show()


def plot_comparison(per_query, configurations, queries, output):
    """Export macro 11-point PR and grouped AP plots using the shared metrics.

    Figures span both columns (7 inches); legends grow with the discovered runs.
    No interactive display or external LaTeX installation is required.
    """
    from itertools import cycle
    from trec_eval_py import RECALL_LEVELS

    plt.switch_backend("Agg")
    count = len(configurations)
    palette = plt.get_cmap("tab10" if count <= 10 else "turbo")
    colors = [palette(i if count <= 10 else i / max(count - 1, 1)) for i in range(count)]
    legend_rows = (count + 5) // 6
    with plt.rc_context(REPORT_STYLE):
        def finish(fig, ax, name):
            ax.set_ylim(0, 1.04)
            ax.set_yticks(np.arange(0, 1.01, .2))
            ax.grid(axis="y", alpha=.3, linewidth=.5)
            ax.set_axisbelow(True)
            ax.legend(loc="lower center", bbox_to_anchor=(.5, 1.02),
                      ncol=min(count, 6), frameon=False)
            fig.tight_layout(pad=.8)
            save_figure(fig, output, name)

        fig, ax = plt.subplots(figsize=(7, 3.2 + .2 * legend_rows))
        markers, lines = cycle(["o", "s", "^", "D", "v", "P", "X"]), cycle(["-", "--", "-.", ":"])
        recall = [float(r) for r in RECALL_LEVELS]
        for config, color in zip(configurations, colors):
            precision = [sum(per_query[config][q][f"iprec_at_recall_{r}"] for q in queries) / len(queries)
                         for r in RECALL_LEVELS]
            ax.plot(recall, precision, color=color, label=config, linewidth=1.5,
                    marker=next(markers), linestyle=next(lines), markersize=4)
        ax.set(xlabel="Pool-relative recall (top 20)", ylabel="Mean interpolated precision", xlim=(-.015, 1.015))
        ax.set_xticks(recall)
        finish(fig, ax, "precision_recall")

        fig, ax = plt.subplots(figsize=(7, 3.2 + .2 * legend_rows))
        positions, width = np.arange(len(queries)), .82 / count
        hatches = cycle(["", "//", "\\\\", "..", "xx", "++", "oo"])
        for i, (config, color) in enumerate(zip(configurations, colors)):
            ax.bar(positions + (i - (count - 1) / 2) * width,
                   [per_query[config][q]["map"] for q in queries], width,
                   color=color, label=config, hatch=next(hatches), edgecolor="white", linewidth=.3)
        ax.set_xticks(positions, [f"Q{q}" for q in queries])
        ax.set(xlabel="Query", ylabel="AP (top 20; judged pool)")
        finish(fig, ax, "ap_per_query")


if __name__ == "__main__":
    main(sys.stdin.readlines())
