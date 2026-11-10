import pandas as pd
import matplotlib.pyplot as plt

df = pd.read_csv("../results/inv_smoke.txt", sep=r"\s+")
t_ns = df.iloc[:, 0] * 1e9
plt.plot(t_ns, df.iloc[:, 1], label="in")
plt.plot(t_ns, df.iloc[:, 2], label="out")
plt.xlabel("Time (ns)")
plt.ylabel("Voltage (V)")
plt.title("PTM 45nm inverter smoke test")
plt.legend()
plt.grid(True)
plt.savefig("../results/inv_smoke.png", dpi=150)
print("Saved ../results/inv_smoke.png")
