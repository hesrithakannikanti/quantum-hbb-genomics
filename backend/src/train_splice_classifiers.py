"""
Classical vs. Quantum DNA Splice-Junction Classification (Full 3,190 Sequences)
Dataset: UCI Molecular Biology (Splice-junction Gene Sequences) - GenBank 64.1
  3,190 real DNA sequences (60 bp each), 3 classes:
    - EI (Exon/Intron boundary / donor)
    - IE (Intron/Exon boundary / acceptor)
    - N  (Neither)

Compares:
  1. Classical LogReg (full 240 one-hot features)
  2. Classical RandomForest (full 240 one-hot features)
  3. Classical RBF SVM (6 PCA features - apples-to-apples)
  4. Quantum Kernel SVM (QSVC, 6 qubits, ZZFeatureMap - apples-to-apples)

Run:
  .\\.venv\\Scripts\\python.exe train_splice_classifiers.py
"""
from __future__ import annotations

import time
import warnings
from collections import Counter
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.decomposition import PCA
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    ConfusionMatrixDisplay,
    accuracy_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
)
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import MinMaxScaler, StandardScaler
from sklearn.svm import SVC

from qiskit.quantum_info import Statevector

warnings.filterwarnings("ignore", category=DeprecationWarning)

DATA_PATH = Path("data/splice/splice.data")
RESULTS_DIR = Path("results")
N_QUBITS = 6
ZZ_REPS = 1
ANGLE_MAX = 0.5  # Quantum kernel bandwidth (avoids phase wrapping)
RANDOM_STATE = 42

BASE_MAP = {"A": 0, "C": 1, "G": 2, "T": 3}
CLASS_NAMES = ["EI", "IE", "N"]
CLASS_TO_ID = {c: i for i, c in enumerate(CLASS_NAMES)}


def make_feature_map(n_qubits: int, reps: int = 1):
    try:
        from qiskit.circuit.library import zz_feature_map

        return zz_feature_map(
            feature_dimension=n_qubits, reps=reps, entanglement="linear"
        )
    except ImportError:
        from qiskit.circuit.library import ZZFeatureMap

        return ZZFeatureMap(
            feature_dimension=n_qubits, reps=reps, entanglement="linear"
        )


def load_splice(path: Path) -> tuple[np.ndarray, np.ndarray, Counter]:
    """Load UCI splice.data (3,190 sequences x 60 bp) into one-hot matrix X and labels y."""
    if not path.exists():
        raise FileNotFoundError(
            f"Dataset not found at {path}. Download it from:\n"
            "https://archive.ics.uci.edu/ml/machine-learning-databases/"
            "molecular-biology/splice-junction-gene-sequences/splice.data"
        )

    labels, seqs = [], []
    ambiguous = 0
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            parts = [p.strip() for p in line.split(",")]
            label_str, seq = parts[0].upper(), parts[2].upper()
            labels.append(CLASS_TO_ID[label_str])
            seqs.append(seq)

    seq_len = len(seqs[0])
    X = np.zeros((len(seqs), seq_len * 4), dtype=np.float64)
    for i, seq in enumerate(seqs):
        for j, base in enumerate(seq):
            if base in BASE_MAP:
                X[i, j * 4 + BASE_MAP[base]] = 1.0
            else:
                ambiguous += 1

    counts = Counter(CLASS_NAMES[l] for l in labels)
    print(f"Loaded {len(seqs)} sequences ({seq_len} bp each, {X.shape[1]} one-hot features)")
    print(f"Class distribution: {dict(counts)} | ambiguous bases ignored: {ambiguous}")
    return X, np.array(labels, dtype=int), counts


def compute_statevectors(X: np.ndarray, feature_map) -> np.ndarray:
    params = list(feature_map.parameters)
    states = np.empty((len(X), 2 ** feature_map.num_qubits), dtype=np.complex128)
    for i, x in enumerate(X):
        bind_map = {p: float(v) for p, v in zip(params, x)}
        states[i] = Statevector.from_instruction(
            feature_map.assign_parameters(bind_map)
        ).data
    return states


def quantum_kernel_matrix(states_a: np.ndarray, states_b: np.ndarray) -> np.ndarray:
    return np.abs(states_a.conj() @ states_b.T) ** 2


def evaluate(name: str, y_true: np.ndarray, y_pred: np.ndarray, fit_sec: float) -> dict:
    return {
        "Model": name,
        "Accuracy": accuracy_score(y_true, y_pred),
        "Precision_Macro": precision_score(y_true, y_pred, average="macro", zero_division=0),
        "Recall_Macro": recall_score(y_true, y_pred, average="macro", zero_division=0),
        "F1_Macro": f1_score(y_true, y_pred, average="macro", zero_division=0),
        "Time_s": fit_sec,
    }


def main():
    RESULTS_DIR.mkdir(exist_ok=True)
    X, y, _ = load_splice(DATA_PATH)

    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, stratify=y, random_state=RANDOM_STATE
    )
    print(f"Split: {len(y_train)} train / {len(y_test)} test")

    # Fit PCA + angle scaling on training set only (no leakage)
    scaler = StandardScaler()
    pca = PCA(n_components=N_QUBITS, random_state=RANDOM_STATE)
    angle_scaler = MinMaxScaler(feature_range=(0.0, ANGLE_MAX))
    Xq_train = angle_scaler.fit_transform(pca.fit_transform(scaler.fit_transform(X_train)))
    Xq_test = angle_scaler.transform(pca.transform(scaler.transform(X_test)))
    print(f"PCA({N_QUBITS}) variance explained (train fit): {pca.explained_variance_ratio_.sum():.1%}\n")

    rows = []

    # 1. Classical LogReg (240 features)
    t0 = time.perf_counter()
    lr = LogisticRegression(max_iter=1000, random_state=RANDOM_STATE)
    lr.fit(X_train, y_train)
    pred_lr = lr.predict(X_test)
    rows.append(evaluate("Classical LogReg (240 features)", y_test, pred_lr, time.perf_counter() - t0))

    # 2. Classical RandomForest (240 features)
    t0 = time.perf_counter()
    rf = RandomForestClassifier(n_estimators=200, random_state=RANDOM_STATE, n_jobs=-1)
    rf.fit(X_train, y_train)
    pred_rf = rf.predict(X_test)
    rows.append(evaluate("Classical RandomForest (240 features)", y_test, pred_rf, time.perf_counter() - t0))

    # 3. Classical RBF SVM (same 6 PCA features as Quantum)
    t0 = time.perf_counter()
    svm_c = SVC(kernel="rbf", C=1.0, random_state=RANDOM_STATE)
    svm_c.fit(Xq_train, y_train)
    pred_svm_c = svm_c.predict(Xq_test)
    rows.append(evaluate(f"Classical RBF SVM ({N_QUBITS} PCA features)", y_test, pred_svm_c, time.perf_counter() - t0))

    # 4. Quantum Kernel SVM (QSVC, 6 qubits, ZZFeatureMap)
    feature_map = make_feature_map(N_QUBITS, reps=ZZ_REPS)
    t0 = time.perf_counter()
    print(f"Computing {len(Xq_train)} train + {len(Xq_test)} test {N_QUBITS}-qubit statevectors...")
    states_train = compute_statevectors(Xq_train, feature_map)
    states_test = compute_statevectors(Xq_test, feature_map)
    K_train = quantum_kernel_matrix(states_train, states_train)
    K_test = quantum_kernel_matrix(states_test, states_train)
    qsvc = SVC(kernel="precomputed", C=1.0, random_state=RANDOM_STATE)
    qsvc.fit(K_train, y_train)
    pred_qsvc = qsvc.predict(K_test)
    rows.append(evaluate(f"Quantum Kernel SVM ({N_QUBITS} qubits)", y_test, pred_qsvc, time.perf_counter() - t0))

    df = pd.DataFrame(rows)
    print("\n=== Test Split Results (638 held-out sequences) ===")
    print(df.to_string(index=False, float_format=lambda v: f"{v:.3f}"))

    csv_out = RESULTS_DIR / "splice_comparison.csv"
    df.to_csv(csv_out, index=False)

    # Save figure: bar chart + Quantum SVM confusion matrix
    fig, axes = plt.subplots(1, 2, figsize=(12.2, 4.9))
    labels = [
        "LogReg\n(240 feat)",
        "RandomForest\n(240 feat)",
        f"RBF SVM\n({N_QUBITS} PCA)",
        f"Quantum QSVC\n({N_QUBITS} qubits)",
    ]
    x_pos = np.arange(len(labels))
    w = 0.35
    axes[0].bar(x_pos - w / 2, df["Accuracy"], w, label="Test Accuracy", color="#4f46e5")
    axes[0].bar(x_pos + w / 2, df["F1_Macro"], w, label="Test Macro F1", color="#00a37a")
    axes[0].set_xticks(x_pos)
    axes[0].set_xticklabels(labels, fontsize=9)
    axes[0].set_ylim(0, 1.12)
    axes[0].set_ylabel("Score")
    axes[0].set_title("Splice-Junction (3,190 DNA seqs): Classical vs. Quantum")
    axes[0].legend(loc="lower left")
    for i, (acc, f1) in enumerate(zip(df["Accuracy"], df["F1_Macro"])):
        axes[0].text(i - w / 2, acc + 0.02, f"{acc:.2f}", ha="center", fontsize=8)
        axes[0].text(i + w / 2, f1 + 0.02, f"{f1:.2f}", ha="center", fontsize=8)

    cm = confusion_matrix(y_test, pred_qsvc)
    disp = ConfusionMatrixDisplay(confusion_matrix=cm, display_labels=CLASS_NAMES)
    disp.plot(ax=axes[1], cmap="Blues", colorbar=False)
    axes[1].set_title(f"Quantum QSVC ({N_QUBITS} qubits) Confusion Matrix")

    fig.tight_layout()
    plot_out = RESULTS_DIR / "splice_comparison.png"
    fig.savefig(plot_out, dpi=150)
    plt.close(fig)

    print(f"\nSaved metrics to: {csv_out}")
    print(f"Saved plot to:    {plot_out}")


if __name__ == "__main__":
    main()
