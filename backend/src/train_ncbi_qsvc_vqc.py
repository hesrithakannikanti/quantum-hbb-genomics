"""
Classical vs. Quantum (QSVC & VQC) Classification on Real NCBI ClinVar HBB Variants
Dataset: data/ncbi_clinvar_hbb.csv (fetched from NCBI ClinVar E-utilities API)
  Real human HBB (beta-globin) variants: Pathogenic/Likely pathogenic vs. Benign/Likely benign.

Models compared (NO leakage - excludes clinical_significance, review_status, traits):
  1. Classical Logistic Regression (full engineered variant features)
  2. Classical Random Forest (full engineered variant features)
  3. Classical RBF SVM (4 PCA features - apples-to-apples)
  4. Quantum Kernel SVM / QSVC (4 qubits, ZZFeatureMap)
  5. Variational Quantum Classifier / VQC (4 qubits, ZZFeatureMap + RealAmplitudes, COBYLA)

Run:
  .\\.venv\\Scripts\\python.exe train_ncbi_qsvc_vqc.py
"""
from __future__ import annotations

import time
import warnings
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.optimize import minimize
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
    roc_auc_score,
)
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import MinMaxScaler, StandardScaler
from sklearn.svm import SVC

from qiskit.quantum_info import Operator, Statevector

warnings.filterwarnings("ignore", category=DeprecationWarning)

DATA_PATH = Path("data/clinvar_hbb/ncbi_clinvar_hbb.csv")
RESULTS_DIR = Path("results")
N_QUBITS = 8
ZZ_REPS = 1
ANSATZ_REPS = 1
ANGLE_MAX = 1.2
VQC_MAXITER = 200
RANDOM_STATE = 42


def make_feature_map(n_qubits: int, reps: int = 1):
    try:
        from qiskit.circuit.library import zz_feature_map

        return zz_feature_map(feature_dimension=n_qubits, reps=reps, entanglement="linear")
    except ImportError:
        from qiskit.circuit.library import ZZFeatureMap

        return ZZFeatureMap(feature_dimension=n_qubits, reps=reps, entanglement="linear")


def make_ansatz(n_qubits: int, reps: int = 2):
    try:
        from qiskit.circuit.library import real_amplitudes

        return real_amplitudes(num_qubits=n_qubits, reps=reps, entanglement="linear")
    except ImportError:
        from qiskit.circuit.library import RealAmplitudes

        return RealAmplitudes(num_qubits=n_qubits, reps=reps, entanglement="linear")


def load_clinvar_hbb(path: Path) -> tuple[pd.DataFrame, np.ndarray, list[str]]:
    df = pd.read_csv(path)
    df = df[df["label"].isin(["Pathogenic", "Benign"])].copy().reset_index(drop=True)
    y = (df["label"] == "Pathogenic").astype(int).to_numpy()

    # Numeric features (strictly biological/genomic, NO label leakage)
    vlen = pd.to_numeric(df["variant_length"], errors="coerce").fillna(1.0).clip(lower=1.0)
    start = pd.to_numeric(df["start_grch38"], errors="coerce")
    start = start.fillna(start.median())
    feat_df = pd.DataFrame(
        {
            "log_variant_length": np.log1p(vlen),
            "start_grch38": start,
        }
    )

    # One-hot variant_type
    vt_dummies = pd.get_dummies(df["variant_type"].fillna("unknown"), prefix="vt", dtype=float)

    # Multi-label one-hot molecular_consequence
    cons_lists = df["molecular_consequence"].fillna("").apply(
        lambda s: [c.strip() for c in str(s).split(";") if c.strip()]
    )
    all_cons = sorted({c for lst in cons_lists for c in lst})
    cons_data = {
        f"mc_{c}": cons_lists.apply(lambda lst, c=c: 1.0 if c in lst else 0.0)
        for c in all_cons
    }
    mc_dummies = pd.DataFrame(cons_data)

    X_df = pd.concat([feat_df, vt_dummies, mc_dummies], axis=1)
    print(f"Loaded NCBI ClinVar HBB binary dataset: {len(df)} variants")
    print(f"  Pathogenic: {int(y.sum())} | Benign: {int((y == 0).sum())}")
    print(f"  Engineered features: {X_df.shape[1]} (numeric + variant_type + molecular_consequence)")
    return X_df, y, list(X_df.columns)


def encode_statevectors(X: np.ndarray, feature_map) -> np.ndarray:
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


def train_vqc(
    states_train: np.ndarray,
    y_train: np.ndarray,
    states_test: np.ndarray,
    feature_map,
    x0_sample: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, list[float], int]:
    """
    Train a real Variational Quantum Classifier (ZZFeatureMap + RealAmplitudes)
    using exact statevector probabilities and COBYLA on binary cross-entropy loss.
    Measures probability of odd Hamming-weight (parity) bitstrings as P(Pathogenic).
    """
    ansatz = make_ansatz(N_QUBITS, reps=ANSATZ_REPS)
    theta_params = list(ansatz.parameters)
    n_params = len(theta_params)
    parity_mask = np.array([bin(i).count("1") % 2 for i in range(2 ** N_QUBITS)], dtype=float)

    rng = np.random.default_rng(RANDOM_STATE)
    init_theta = rng.uniform(-np.pi, np.pi, size=n_params)

    # Sanity check: matrix multiplication equals full Qiskit circuit composition
    fm_bound = feature_map.assign_parameters(
        {p: float(v) for p, v in zip(feature_map.parameters, x0_sample)}
    )
    an_bound = ansatz.assign_parameters({p: float(v) for p, v in zip(theta_params, init_theta)})
    full_sv = Statevector.from_instruction(fm_bound.compose(an_bound)).data
    fast_sv = Operator(an_bound).data @ states_train[0]
    assert np.allclose(full_sv, fast_sv, atol=1e-10), "VQC statevector mismatch!"

    loss_history: list[float] = []
    eps = 1e-6

    def probs_from_theta(states: np.ndarray, theta: np.ndarray) -> np.ndarray:
        U = Operator(
            ansatz.assign_parameters({p: float(v) for p, v in zip(theta_params, theta)})
        ).data
        evolved = states @ U.T
        p1 = (np.abs(evolved) ** 2) @ parity_mask
        return np.clip(p1, eps, 1.0 - eps)

    # Class weights for imbalanced Pathogenic (37%) vs Benign (63%)
    w_pos = len(y_train) / (2.0 * y_train.sum())
    w_neg = len(y_train) / (2.0 * (len(y_train) - y_train.sum()))
    sample_w = np.where(y_train == 1, w_pos, w_neg)

    def objective(theta: np.ndarray) -> float:
        p1 = probs_from_theta(states_train, theta)
        bce = -np.mean(sample_w * (y_train * np.log(p1) + (1 - y_train) * np.log(1.0 - p1)))
        loss_history.append(float(bce))
        return float(bce)

    res = minimize(
        objective,
        init_theta,
        method="COBYLA",
        options={"maxiter": VQC_MAXITER, "rhobeg": 0.5},
    )
    best_theta = res.x
    test_probs = probs_from_theta(states_test, best_theta)
    test_preds = (test_probs >= 0.5).astype(int)
    return test_preds, test_probs, loss_history, n_params


def evaluate(name: str, y_true: np.ndarray, y_pred: np.ndarray, y_score: np.ndarray, fit_sec: float) -> dict:
    return {
        "Model": name,
        "Accuracy": accuracy_score(y_true, y_pred),
        "Precision": precision_score(y_true, y_pred, zero_division=0),
        "Recall": recall_score(y_true, y_pred, zero_division=0),
        "F1": f1_score(y_true, y_pred, zero_division=0),
        "ROC_AUC": roc_auc_score(y_true, y_score),
        "Time_s": fit_sec,
    }


def main():
    RESULTS_DIR.mkdir(exist_ok=True)
    X_df, y, _ = load_clinvar_hbb(DATA_PATH)
    X = X_df.to_numpy(dtype=np.float64)

    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, stratify=y, random_state=RANDOM_STATE
    )
    print(f"Split: {len(y_train)} train / {len(y_test)} test")

    # Preprocessing for full classical linear/SVM models
    sc_full = StandardScaler()
    Xf_train = sc_full.fit_transform(X_train)
    Xf_test = sc_full.transform(X_test)

    # Preprocessing for 4-qubit quantum models (fit on train only)
    sc_q = StandardScaler()
    pca = PCA(n_components=N_QUBITS, random_state=RANDOM_STATE)
    angle_scaler = MinMaxScaler(feature_range=(0.0, ANGLE_MAX))
    Xq_train = angle_scaler.fit_transform(pca.fit_transform(sc_q.fit_transform(X_train)))
    Xq_test = angle_scaler.transform(pca.transform(sc_q.transform(X_test)))
    print(f"PCA({N_QUBITS}) variance explained (train fit): {pca.explained_variance_ratio_.sum():.1%}\n")

    rows = []

    # 1. Classical Logistic Regression (full features)
    t0 = time.perf_counter()
    lr = LogisticRegression(max_iter=1000, random_state=RANDOM_STATE).fit(Xf_train, y_train)
    p_lr = lr.predict(Xf_test)
    s_lr = lr.predict_proba(Xf_test)[:, 1]
    rows.append(evaluate("Classical LogReg (full)", y_test, p_lr, s_lr, time.perf_counter() - t0))

    # 2. Classical Random Forest (full features)
    t0 = time.perf_counter()
    rf = RandomForestClassifier(n_estimators=200, random_state=RANDOM_STATE, n_jobs=-1).fit(X_train, y_train)
    p_rf = rf.predict(X_test)
    s_rf = rf.predict_proba(X_test)[:, 1]
    rows.append(evaluate("Classical RandomForest (full)", y_test, p_rf, s_rf, time.perf_counter() - t0))

    # 3. Classical RBF SVM (4 PCA features)
    t0 = time.perf_counter()
    svm_c = SVC(kernel="rbf", C=1.0, probability=True, random_state=RANDOM_STATE).fit(Xq_train, y_train)
    p_sc = svm_c.predict(Xq_test)
    s_sc = svm_c.predict_proba(Xq_test)[:, 1]
    rows.append(evaluate(f"Classical RBF SVM ({N_QUBITS} PCA)", y_test, p_sc, s_sc, time.perf_counter() - t0))

    # Shared encoded statevectors for both quantum models
    feature_map = make_feature_map(N_QUBITS, reps=ZZ_REPS)
    t_enc = time.perf_counter()
    states_train = encode_statevectors(Xq_train, feature_map)
    states_test = encode_statevectors(Xq_test, feature_map)
    enc_sec = time.perf_counter() - t_enc

    # 4. Quantum Kernel SVM (QSVC)
    t0 = time.perf_counter()
    K_train = quantum_kernel_matrix(states_train, states_train)
    K_test = quantum_kernel_matrix(states_test, states_train)
    qsvc = SVC(kernel="precomputed", C=1.0, probability=True, random_state=RANDOM_STATE).fit(K_train, y_train)
    p_qsvc = qsvc.predict(K_test)
    s_qsvc = qsvc.predict_proba(K_test)[:, 1]
    rows.append(evaluate(f"Quantum QSVC ({N_QUBITS} qubits)", y_test, p_qsvc, s_qsvc, enc_sec + (time.perf_counter() - t0)))

    # 5. Variational Quantum Classifier (VQC)
    t0 = time.perf_counter()
    p_vqc, s_vqc, loss_history, n_params = train_vqc(
        states_train, y_train, states_test, feature_map, Xq_train[0]
    )
    rows.append(evaluate(f"Quantum VQC ({N_QUBITS}q, {n_params}p)", y_test, p_vqc, s_vqc, enc_sec + (time.perf_counter() - t0)))

    df = pd.DataFrame(rows)
    print("=== Test Split Results (NCBI ClinVar HBB, held-out variants) ===")
    print(df.to_string(index=False, float_format=lambda v: f"{v:.3f}"))
    print(f"\nVQC loss: start={loss_history[0]:.3f} -> final={loss_history[-1]:.3f} ({len(loss_history)} evals)")

    csv_out = RESULTS_DIR / "ncbi_hbb_comparison.csv"
    df.to_csv(csv_out, index=False)

    # 3-panel plot: metrics bar chart, VQC training loss curve, confusion matrices
    fig, axes = plt.subplots(1, 3, figsize=(16.5, 4.8))

    short_labels = [
        "LogReg\n(full)",
        "RF\n(full)",
        f"RBF SVM\n({N_QUBITS} PCA)",
        f"QSVC\n({N_QUBITS}q)",
        f"VQC\n({N_QUBITS}q,{n_params}p)",
    ]
    x_pos = np.arange(len(short_labels))
    w = 0.27
    axes[0].bar(x_pos - w, df["Accuracy"], w, label="Accuracy", color="#4f46e5")
    axes[0].bar(x_pos, df["F1"], w, label="F1", color="#00a37a")
    axes[0].bar(x_pos + w, df["ROC_AUC"], w, label="ROC-AUC", color="#f59e0b")
    axes[0].set_xticks(x_pos)
    axes[0].set_xticklabels(short_labels, fontsize=8.5)
    axes[0].set_ylim(0, 1.12)
    axes[0].set_ylabel("Score")
    axes[0].set_title("NCBI ClinVar HBB: Classical vs. QSVC vs. VQC")
    axes[0].legend(loc="lower right", fontsize=8)
    for i, acc in enumerate(df["Accuracy"]):
        axes[0].text(i - w, acc + 0.02, f"{acc:.2f}", ha="center", fontsize=7.5)

    axes[1].plot(loss_history, color="#7c3aed", linewidth=2)
    axes[1].set_title("VQC Training Loss (COBYLA, Binary Cross-Entropy)")
    axes[1].set_xlabel("Optimization iteration")
    axes[1].set_ylabel("Loss")
    axes[1].grid(alpha=0.25)

    cm = confusion_matrix(y_test, p_vqc)
    ConfusionMatrixDisplay(cm, display_labels=["Benign", "Pathogenic"]).plot(
        ax=axes[2], cmap="Purples", colorbar=False
    )
    axes[2].set_title(f"Quantum VQC ({N_QUBITS} qubits) Confusion Matrix")

    fig.tight_layout()
    plot_out = RESULTS_DIR / "ncbi_hbb_comparison.png"
    fig.savefig(plot_out, dpi=150)
    plt.close(fig)

    print(f"\nSaved metrics to: {csv_out}")
    print(f"Saved plot to:    {plot_out}")


if __name__ == "__main__":
    main()
