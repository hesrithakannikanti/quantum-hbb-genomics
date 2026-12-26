"""
Classical vs. Quantum DNA Sequence Classification
Dataset: UCI Molecular Biology (Promoter Gene Sequences) - 106 E. coli sequences (57 bp each)

Compares:
  1. Classical models (Logistic Regression, Random Forest on full 228 one-hot features)
  2. Classical RBF SVM on the SAME 4 PCA features (apples-to-apples comparison)
  3. Quantum Kernel SVM (QSVC) using a 4-qubit ZZFeatureMap in Qiskit

Run:
  .\\.venv\\Scripts\\python.exe train_dna_classifiers.py
"""
from __future__ import annotations

import os
import time
import warnings
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.decomposition import PCA
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score, precision_score, recall_score
from sklearn.model_selection import StratifiedKFold, train_test_split
from sklearn.preprocessing import MinMaxScaler, StandardScaler
from sklearn.svm import SVC

from qiskit.quantum_info import Statevector

warnings.filterwarnings("ignore", category=DeprecationWarning)

DATA_PATH = Path("data/promoters/promoters.data")
RESULTS_DIR = Path("results")
N_QUBITS = 4
ZZ_REPS = 1
ANGLE_MAX = 0.25  # Quantum kernel bandwidth (avoids phase wrapping in ZZFeatureMap)
RANDOM_STATE = 42
BASE_MAP = {"a": 0, "c": 1, "g": 2, "t": 3}


def make_feature_map(n_qubits: int, reps: int = 2):
    """Build Qiskit ZZ feature map (supports both Qiskit 1.x and 2.x)."""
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


def load_promoters(path: Path) -> tuple[np.ndarray, np.ndarray, list[str]]:
    """Load UCI promoters.data into one-hot matrix X, binary labels y, and sequence names."""
    if not path.exists():
        raise FileNotFoundError(
            f"Dataset not found at {path}. Download it from:\n"
            "https://archive.ics.uci.edu/ml/machine-learning-databases/"
            "molecular-biology/promoter-gene-sequences/promoters.data"
        )

    labels, names, seqs = [], [], []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            parts = [p.strip() for p in line.split(",")]
            label_str, name, seq = parts[0], parts[1], parts[2].replace("\t", "").lower()
            labels.append(1 if label_str == "+" else 0)
            names.append(name)
            seqs.append(seq)

    seq_len = len(seqs[0])
    X = np.zeros((len(seqs), seq_len * 4), dtype=np.float64)
    for i, seq in enumerate(seqs):
        for j, base in enumerate(seq):
            if base in BASE_MAP:
                X[i, j * 4 + BASE_MAP[base]] = 1.0

    return X, np.array(labels, dtype=int), names


def compute_statevectors(X: np.ndarray, feature_map) -> np.ndarray:
    """Map each classical feature vector x to its quantum state |phi(x)>."""
    params = list(feature_map.parameters)
    states = []
    for x in X:
        bind_map = {p: float(v) for p, v in zip(params, x)}
        qc = feature_map.assign_parameters(bind_map)
        states.append(Statevector.from_instruction(qc).data)
    return np.asarray(states)


def quantum_kernel_matrix(states_a: np.ndarray, states_b: np.ndarray) -> np.ndarray:
    """Exact fidelity kernel K(x, y) = |<phi(x) | phi(y)>|^2."""
    overlaps = states_a.conj() @ states_b.T
    return np.abs(overlaps) ** 2


def fit_quantum_preprocessing(X_train: np.ndarray, X_test: np.ndarray, n_qubits: int):
    """Fit scaler -> PCA -> MinMax[0, ANGLE_MAX] on training set only (no data leakage)."""
    scaler = StandardScaler()
    pca = PCA(n_components=n_qubits, random_state=RANDOM_STATE)
    angle_scaler = MinMaxScaler(feature_range=(0.0, ANGLE_MAX))

    X_tr = angle_scaler.fit_transform(pca.fit_transform(scaler.fit_transform(X_train)))
    X_te = angle_scaler.transform(pca.transform(scaler.transform(X_test)))
    return X_tr, X_te, pca.explained_variance_ratio_.sum()


def evaluate(name: str, y_true: np.ndarray, y_pred: np.ndarray, fit_sec: float) -> dict:
    return {
        "Model": name,
        "Accuracy": accuracy_score(y_true, y_pred),
        "Precision": precision_score(y_true, y_pred, zero_division=0),
        "Recall": recall_score(y_true, y_pred, zero_division=0),
        "F1": f1_score(y_true, y_pred, zero_division=0),
        "Time_s": fit_sec,
    }


def main():
    RESULTS_DIR.mkdir(exist_ok=True)
    X, y, _ = load_promoters(DATA_PATH)
    print(f"Loaded UCI Promoter dataset: {X.shape[0]} sequences, {X.shape[1]} one-hot features (57 bp x 4)")
    print(f"Class balance: {int(y.sum())} promoters (+), {int((y == 0).sum())} non-promoters (-)\n")

    # 80/20 stratified split
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, stratify=y, random_state=RANDOM_STATE
    )
    print(f"Split: {len(y_train)} train / {len(y_test)} test\n")

    # Compress to 4 qubits for apples-to-apples quantum vs classical comparison
    Xq_train, Xq_test, var_kept = fit_quantum_preprocessing(X_train, X_test, N_QUBITS)
    print(f"PCA({N_QUBITS}) variance explained (train fit): {var_kept:.1%}\n")

    rows = []

    # 1. Classical Logistic Regression (full 228 features)
    t0 = time.perf_counter()
    lr = LogisticRegression(max_iter=1000, random_state=RANDOM_STATE)
    lr.fit(X_train, y_train)
    pred_lr = lr.predict(X_test)
    rows.append(evaluate("Classical LogReg (228 features)", y_test, pred_lr, time.perf_counter() - t0))

    # 2. Classical Random Forest (full 228 features)
    t0 = time.perf_counter()
    rf = RandomForestClassifier(n_estimators=200, random_state=RANDOM_STATE)
    rf.fit(X_train, y_train)
    pred_rf = rf.predict(X_test)
    rows.append(evaluate("Classical RandomForest (228 features)", y_test, pred_rf, time.perf_counter() - t0))

    # 3. Classical RBF SVM (same 4 PCA features as Quantum)
    t0 = time.perf_counter()
    svm_c = SVC(kernel="rbf", C=1.0, random_state=RANDOM_STATE)
    svm_c.fit(Xq_train, y_train)
    pred_svm_c = svm_c.predict(Xq_test)
    rows.append(evaluate(f"Classical RBF SVM ({N_QUBITS} PCA features)", y_test, pred_svm_c, time.perf_counter() - t0))

    # 4. Quantum Kernel SVM (QSVC, 4 qubits, ZZFeatureMap)
    feature_map = make_feature_map(N_QUBITS, reps=ZZ_REPS)
    t0 = time.perf_counter()
    states_train = compute_statevectors(Xq_train, feature_map)
    states_test = compute_statevectors(Xq_test, feature_map)
    K_train = quantum_kernel_matrix(states_train, states_train)
    K_test = quantum_kernel_matrix(states_test, states_train)
    qsvc = SVC(kernel="precomputed", C=1.0, random_state=RANDOM_STATE)
    qsvc.fit(K_train, y_train)
    pred_qsvc = qsvc.predict(K_test)
    rows.append(evaluate(f"Quantum Kernel SVM ({N_QUBITS} qubits)", y_test, pred_qsvc, time.perf_counter() - t0))

    df = pd.DataFrame(rows)
    print("=== Single 80/20 Test Split Results ===")
    print(df.to_string(index=False, float_format=lambda v: f"{v:.3f}"))

    # 5-fold stratified CV for more reliable comparison
    skf = StratifiedKFold(n_splits=5, shuffle=True, random_state=RANDOM_STATE)
    cv_classical_full, cv_classical_4, cv_quantum_4 = [], [], []
    for tr_idx, te_idx in skf.split(X, y):
        # Classical full
        m_full = LogisticRegression(max_iter=1000, random_state=RANDOM_STATE).fit(X[tr_idx], y[tr_idx])
        cv_classical_full.append(accuracy_score(y[te_idx], m_full.predict(X[te_idx])))

        # Shared 4-feature projection
        xtr, xte, _ = fit_quantum_preprocessing(X[tr_idx], X[te_idx], N_QUBITS)

        # Classical 4-feature RBF SVM
        m_c4 = SVC(kernel="rbf", C=1.0, random_state=RANDOM_STATE).fit(xtr, y[tr_idx])
        cv_classical_4.append(accuracy_score(y[te_idx], m_c4.predict(xte)))

        # Quantum 4-qubit QSVC
        st_tr = compute_statevectors(xtr, feature_map)
        st_te = compute_statevectors(xte, feature_map)
        k_tr = quantum_kernel_matrix(st_tr, st_tr)
        k_te = quantum_kernel_matrix(st_te, st_tr)
        m_q4 = SVC(kernel="precomputed", C=1.0, random_state=RANDOM_STATE).fit(k_tr, y[tr_idx])
        cv_quantum_4.append(accuracy_score(y[te_idx], m_q4.predict(k_te)))

    print("\n=== 5-Fold Stratified Cross-Validation Accuracy ===")
    print(f"Classical LogReg (228 features):     {np.mean(cv_classical_full):.3f} +/- {np.std(cv_classical_full):.3f}")
    print(f"Classical RBF SVM ({N_QUBITS} PCA features):  {np.mean(cv_classical_4):.3f} +/- {np.std(cv_classical_4):.3f}")
    print(f"Quantum Kernel SVM ({N_QUBITS} qubits):       {np.mean(cv_quantum_4):.3f} +/- {np.std(cv_quantum_4):.3f}")

    # Save CSV
    df["CV_Mean_Acc"] = [
        np.mean(cv_classical_full),
        np.nan,
        np.mean(cv_classical_4),
        np.mean(cv_quantum_4),
    ]
    df["CV_Std_Acc"] = [
        np.std(cv_classical_full),
        np.nan,
        np.std(cv_classical_4),
        np.std(cv_quantum_4),
    ]
    csv_out = RESULTS_DIR / "promoter_comparison.csv"
    df.to_csv(csv_out, index=False)

    # Save comparison figure
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.8))

    labels = [
        "LogReg\n(228 feat)",
        "RandomForest\n(228 feat)",
        f"RBF SVM\n({N_QUBITS} PCA)",
        f"Quantum QSVC\n({N_QUBITS} qubits)",
    ]
    x_pos = np.arange(len(labels))
    w = 0.35
    axes[0].bar(x_pos - w / 2, df["Accuracy"], w, label="Test Accuracy", color="#4f46e5")
    axes[0].bar(x_pos + w / 2, df["F1"], w, label="Test F1", color="#00a37a")
    axes[0].set_xticks(x_pos)
    axes[0].set_xticklabels(labels, fontsize=9)
    axes[0].set_ylim(0, 1.12)
    axes[0].set_ylabel("Score")
    axes[0].set_title("Classical vs. Quantum DNA Classification (Test Split)")
    axes[0].legend(loc="lower right")
    for i, (acc, f1) in enumerate(zip(df["Accuracy"], df["F1"])):
        axes[0].text(i - w / 2, acc + 0.02, f"{acc:.2f}", ha="center", fontsize=8)
        axes[0].text(i + w / 2, f1 + 0.02, f"{f1:.2f}", ha="center", fontsize=8)

    order = np.argsort(y_train)
    im = axes[1].imshow(K_train[np.ix_(order, order)], cmap="viridis", vmin=0, vmax=1)
    axes[1].set_title(f"Quantum Kernel Matrix ({N_QUBITS}-Qubit ZZFeatureMap)")
    axes[1].set_xlabel("Train sample (sorted: 0=non-promoter, 1=promoter)")
    axes[1].set_ylabel("Train sample")
    fig.colorbar(im, ax=axes[1], fraction=0.046, pad=0.04, label="Fidelity |<phi(x)|phi(y)>|^2")

    fig.tight_layout()
    plot_out = RESULTS_DIR / "promoter_comparison.png"
    fig.savefig(plot_out, dpi=150)
    plt.close(fig)

    print(f"\nSaved metrics to: {csv_out}")
    print(f"Saved plot to:    {plot_out}")


if __name__ == "__main__":
    main()
