"""gem5 system for the QRAM host-side runs (gem5_host/).

Run through scripts/run_gem5_sweep.py, or by hand from the repository root:
    ~/gem5/build/X86/gem5.opt --outdir=OUT gem5_host/configs/qram_host.py \
        --binary gem5_host/workload/qram_loader --n 4096 --mode load \
        --leaf-latency-ns 2.55

System (syscall-emulation mode, one x86 core):
    CPU     out-of-order X86O3CPU at 3 GHz (or --cpu timing for X86TimingSimpleCPU)
    Caches  32 KiB L1-I, 32 KiB L1-D, 1 MiB L2
    DRAM    DDR4-2400 x64 (8 x8 chips), one channel, one rank, 512 MiB,
            gem5's DRAMPower-based energy statistics
    Leaf    the QRAM's leaf memory: a SimpleMemory at physical address 4 GiB,
            mapped uncacheable into the program at virtual address 0x200000000.
            Every access takes --leaf-latency-ns, and its bandwidth is limited
            to one 32-bit word per access time, so the CPU writes or reads the
            leaves one word at a time, as Stage 5 assumes.
"""
import argparse

import m5
from m5.objects import *

parser = argparse.ArgumentParser()
parser.add_argument("--binary", required=True)
parser.add_argument("--n", type=int, required=True, help="number of 32-bit words")
parser.add_argument("--mode", choices=["load", "scan"], required=True)
parser.add_argument("--leaf-latency-ns", type=float, required=True,
                    help="leaf memory time per 32-bit access (write time for load, "
                         "read time for scan)")
parser.add_argument("--cpu", choices=["o3", "timing"], default="o3")
parser.add_argument("--cpu-clock", default="3GHz")
args = parser.parse_args()

LEAF_PADDR = 0x100000000      # 4 GiB, outside main memory
LEAF_VADDR = 0x200000000      # as in qram_loader.c
LEAF_BYTES = 64 * 1024 * 1024
PAGE = 4096


class L1Cache(Cache):
    assoc = 8
    tag_latency = 2
    data_latency = 2
    response_latency = 2
    mshrs = 16
    tgts_per_mshr = 20


class L2Cache(Cache):
    size = "1MiB"
    assoc = 16
    tag_latency = 12
    data_latency = 12
    response_latency = 12
    mshrs = 32
    tgts_per_mshr = 12


system = System()
system.clk_domain = SrcClockDomain(clock=args.cpu_clock, voltage_domain=VoltageDomain())
system.mem_mode = "timing"
system.mem_ranges = [AddrRange("512MiB")]

system.cpu = X86O3CPU() if args.cpu == "o3" else X86TimingSimpleCPU()

system.cpu.icache = L1Cache(size="32KiB")
system.cpu.dcache = L1Cache(size="32KiB")
system.cpu.icache_port = system.cpu.icache.cpu_side
system.cpu.dcache_port = system.cpu.dcache.cpu_side

system.l2bus = L2XBar()
system.cpu.icache.mem_side = system.l2bus.cpu_side_ports
system.cpu.dcache.mem_side = system.l2bus.cpu_side_ports
system.l2cache = L2Cache()
system.l2cache.cpu_side = system.l2bus.mem_side_ports

system.membus = SystemXBar()
system.l2cache.mem_side = system.membus.cpu_side_ports

system.cpu.createInterruptController()
system.cpu.interrupts[0].pio = system.membus.mem_side_ports
system.cpu.interrupts[0].int_requestor = system.membus.cpu_side_ports
system.cpu.interrupts[0].int_responder = system.membus.mem_side_ports
system.system_port = system.membus.cpu_side_ports

# Main memory: DDR4-2400, one rank, as in the Ramulator runs
system.mem_ctrl = MemCtrl()
system.mem_ctrl.dram = DDR4_2400_8x8(range=system.mem_ranges[0], ranks_per_channel=1)
system.mem_ctrl.port = system.membus.mem_side_ports

# QRAM leaf memory: one 32-bit word per access time
bytes_per_s = 4 / (args.leaf_latency_ns * 1e-9)
system.leaf = SimpleMemory(
    range=AddrRange(LEAF_PADDR, size=LEAF_BYTES),
    latency=f"{args.leaf_latency_ns}ns",
    bandwidth=f"{bytes_per_s:.0f}B/s",
)
system.leaf.port = system.membus.mem_side_ports

system.workload = SEWorkload.init_compatible(args.binary)
process = Process(cmd=[args.binary, str(args.n), args.mode])
system.cpu.workload = process
system.cpu.createThreads()

root = Root(full_system=False, system=system)
m5.instantiate()

# Map the leaf memory into the program's address space, uncacheable
map_bytes = ((args.n * 4 + PAGE - 1) // PAGE) * PAGE
process.map(LEAF_VADDR, LEAF_PADDR, map_bytes, False)

event = m5.simulate()
print(f"Exited at tick {m5.curTick()}: {event.getCause()}")
