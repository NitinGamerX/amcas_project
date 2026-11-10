"""Plot the waveforms from tb_cells.sp (NAND2, transmission gate, DFF)."""
import pandas as pd
import matplotlib.pyplot as plt

df = pd.read_csv("../results/tb_cells.txt", sep=r"\s+")
t = df.iloc[:, 0] * 1e9  # time in ns

panels = [
    ("NAND2", ["v(na)", "v(nb)", "v(ny)"], ["a", "b", "y"]),
    ("Transmission gate", ["v(tin)", "v(ten)", "v(tout)"], ["in", "en", "out"]),
    ("D flip-flop", ["v(dclk)", "v(dd)", "v(dq)"], ["clk", "d", "q"]),
]

fig, axes = plt.subplots(len(panels), 1, figsize=(9, 8), sharex=True)
for ax, (title, cols, labels) in zip(axes, panels):
    for col, label in zip(cols, labels):
        ax.plot(t, df[col], label=label)
    ax.set_title(title)
    ax.set_ylabel("V")
    ax.set_ylim(-0.1, 1.2)
    ax.grid(True)
    ax.legend(loc="upper right", fontsize=8)
axes[-1].set_xlabel("Time (ns)")
fig.tight_layout()
fig.savefig("../results/tb_cells.png", dpi=150)
print("Saved ../results/tb_cells.png")
