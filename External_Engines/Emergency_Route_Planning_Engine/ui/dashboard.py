import matplotlib.pyplot as plt


def plot_comparison(runs, save_path="benchmark_results.png"):
    if not runs:
        print("No runs to plot")
        return

    algos = [r["algorithm"] for r in runs]
    nodes = [r["total_nodes_explored"] for r in runs]
    durations = [r["duration"] for r in runs]
    survival = [r["survival_rate"] * 100 for r in runs]
    avg_paths = [r["avg_path_length"] for r in runs]

    fig, axes = plt.subplots(2, 2, figsize=(12, 8))
    fig.suptitle("Algorithm Comparison", fontsize=14, fontweight='bold')

    axes[0, 0].bar(algos, nodes, color='steelblue')
    axes[0, 0].set_title("Nodes Explored")
    axes[0, 0].set_ylabel("count")

    axes[0, 1].bar(algos, durations, color='orange')
    axes[0, 1].set_title("Runtime (sec)")

    axes[1, 0].bar(algos, survival, color='green')
    axes[1, 0].set_title("Survival Rate (%)")
    axes[1, 0].set_ylim(0, 105)

    axes[1, 1].bar(algos, avg_paths, color='purple')
    axes[1, 1].set_title("Avg Path Length")

    plt.tight_layout()
    plt.savefig(save_path, dpi=120)
    plt.show()
    print(f"Saved chart to {save_path}")
