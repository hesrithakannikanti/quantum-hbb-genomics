"""
Accelerated Genomic Sequence Analysis and Variant Calling (Quantum Project)
Grover search maps DNA reads to a reference; a pileup then calls variants.

Install:  pip install qiskit qiskit-aer
Run:      python quantum_variant_calling.py
"""
import math
from collections import defaultdict
from qiskit import QuantumCircuit, transpile
from qiskit_aer import AerSimulator

# ---------- Dataset (HBB exon 1 fragment, sickle-cell style A>T at pos 20) ----------
REF = "ATGGTGCATCTGACTCCTGAGGAGAAGTCTGCCGTTACTGCCCTGTGGGGCAAGGTGAACGTGGATGAAGTTGGTGGTGAGGCCCTGGGCAGG"
RL, VAR_POS = 24, 19                      # read length, 0-based variant position
W = len(REF) - RL + 1                      # number of candidate windows
NQ = math.ceil(math.log2(W))               # qubits needed to index positions
ALT_STARTS = {3, 9, 15, 18}                # reads carrying the variant (heterozygous)


def make_reads():
    reads = []
    for s in [0, 3, 6, 9, 12, 15, 18, 21, 30, 40, 50, 60]:
        seq = list(REF)
        if s in ALT_STARTS:
            seq[VAR_POS] = "T"
        if s == 21:                        # one sequencing error at pos 31
            seq[30] = "A" if seq[30] == "G" else "G"
        reads.append(("".join(seq[s:s + RL]), s))
    return reads


def hamming(a, b):
    return sum(x != y for x, y in zip(a, b))


def matching_windows(read, max_mm=2):
    """Classical pre-computation of the oracle's marked states."""
    return [p for p in range(W) if hamming(REF[p:p + RL], read) <= max_mm]


# ---------- Quantum circuit ----------
def phase_flip(qc, n, state):
    """Flip the phase of basis state |state> (qubit i holds bit i)."""
    bits = format(state, f"0{n}b")[::-1]
    zeros = [i for i, b in enumerate(bits) if b == "0"]
    for i in zeros:
        qc.x(i)
    qc.h(n - 1)
    qc.mcx(list(range(n - 1)), n - 1)
    qc.h(n - 1)
    for i in zeros:
        qc.x(i)


def diffusion(qc, n):
    qc.h(range(n))
    qc.x(range(n))
    qc.h(n - 1)
    qc.mcx(list(range(n - 1)), n - 1)
    qc.h(n - 1)
    qc.x(range(n))
    qc.h(range(n))


def grover_circuit(marked, n):
    N = 2 ** n
    k = max(1, int(math.pi / 4 * math.sqrt(N / len(marked))))
    qc = QuantumCircuit(n, n)
    qc.h(range(n))
    for _ in range(k):
        for m in marked:                   # oracle U_f
            phase_flip(qc, n, m)
        diffusion(qc, n)                   # amplitude amplification
    qc.measure(range(n), range(n))
    return qc, k


def quantum_map(read, backend, shots=1024):
    marked = matching_windows(read)
    qc, k = grover_circuit(marked, NQ)
    counts = backend.run(transpile(qc, backend), shots=shots).result().get_counts()
    best = max(counts, key=counts.get)
    pos = int(best, 2)
    return pos, counts[best] / shots, k, len(marked)


# ---------- Pipeline ----------
def main():
    backend = AerSimulator()
    reads = make_reads()
    pile = defaultdict(lambda: {"depth": 0, "alt": defaultdict(int)})
    correct = total_k = 0

    print(f"Reference length {len(REF)}, windows N={W}, qubits n={NQ}\n")
    print(f"{'Read':<5}{'Marked':<8}{'Iters':<7}{'P(top)':<9}{'Mapped':<8}{'True':<6}OK")
    for i, (seq, true_start) in enumerate(reads, 1):
        pos, p, k, m = quantum_map(seq, backend)
        ok = pos == true_start
        correct += ok
        total_k += k
        print(f"R{i:<4}{m:<8}{k:<7}{p:<9.2f}{pos + 1:<8}{true_start + 1:<6}{'Y' if ok else 'N'}")
        for j, base in enumerate(seq):
            x = pos + j
            pile[x]["depth"] += 1
            if base != REF[x]:
                pile[x]["alt"][base] += 1

    print("\nVariant calls (min 3 alt reads, VAF >= 0.2)")
    print(f"{'POS':<5}{'REF':<5}{'ALT':<5}{'DEPTH':<7}{'ALT_N':<7}{'VAF':<6}STATUS")
    for x in sorted(pile):
        for alt, n in pile[x]["alt"].items():
            vaf = n / pile[x]["depth"]
            ok = n >= 3 and vaf >= 0.2
            print(f"{x + 1:<5}{REF[x]:<5}{alt:<5}{pile[x]['depth']:<7}{n:<7}{vaf:<6.2f}"
                  f"{'PASS' if ok else 'filtered'}")

    classical = len(reads) * W
    print(f"\nMapped correctly: {correct}/{len(reads)}")
    print(f"Classical position checks: {classical} | Grover oracle queries: {total_k}")
    print(f"Reduction: {classical / total_k:.1f}x")


if __name__ == "__main__":
    main()
