"""Create a preserved, normalized ClinVar copy and run leakage-safe dry runs.

The source CSV is never overwritten. Binary rows are split by variant name with
StratifiedGroupKFold so repeat ClinVar records stay on one side of the split.
All feature imputation and category vocabularies are fitted on the training fold.
Quantum models use an ideal local statevector simulator; this file submits no
IBM jobs.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from dotenv import load_dotenv
from sklearn.decomposition import PCA
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score, precision_score, recall_score
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.preprocessing import MinMaxScaler, StandardScaler
from sklearn.svm import SVC

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from train_ncbi_qsvc_vqc import (  # noqa: E402
    encode_statevectors,
    make_feature_map,
    quantum_kernel_matrix,
)

SOURCE = ROOT / "data" / "clinvar_hbb" / "ncbi_clinvar_hbb.csv"
CLEAN = ROOT / "data" / "clinvar_hbb" / "ncbi_clinvar_hbb_clean.csv"
MANIFEST = ROOT / "data" / "clinvar_hbb" / "ncbi_clinvar_hbb_clean_split.csv"
RESULTS = ROOT / "results" / "ncbi_hbb_clean_dry_run.csv"
RANDOM_STATE = 42


def metric_row(name: str, y_true: np.ndarray, y_pred: np.ndarray) -> dict:
    return {
        "Model": name,
        "Accuracy": accuracy_score(y_true, y_pred),
        "Precision": precision_score(y_true, y_pred, zero_division=0),
        "Recall": recall_score(y_true, y_pred, zero_division=0),
        "F1": f1_score(y_true, y_pred, zero_division=0),
    }


def consequence_tokens(value) -> set[str]:
    if pd.isna(value):
        return set()
    return {token.strip() for token in str(value).split(";") if token.strip()}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--noise-sim", action="store_true", help="run laptop-only Aer with current IBM calibration noise")
    parser.add_argument("--noise-backend", default="ibm_fez")
    parser.add_argument("--noise-samples", type=int, default=48)
    parser.add_argument("--shots", type=int, default=64)
    args = parser.parse_args()

    raw = pd.read_csv(SOURCE)
    required = {
        "clinvar_id", "variation_name", "variant_type", "label",
        "start_grch38", "variant_length", "molecular_consequence",
    }
    missing_columns = required - set(raw.columns)
    if missing_columns:
        raise ValueError(f"Required columns are missing: {sorted(missing_columns)}")

    before = len(raw)
    clean = raw.copy()
    text_columns = clean.select_dtypes(include=["object", "string"]).columns
    for column in text_columns:
        clean[column] = clean[column].map(
            lambda value: value.strip() if isinstance(value, str) else value
        )
    clean["label"] = clean["label"].astype("string").str.strip()
    exact_duplicates = int(clean.duplicated().sum())
    clean = clean.drop_duplicates().reset_index(drop=True)
    duplicate_ids = int(clean["clinvar_id"].duplicated().sum())
    if duplicate_ids:
        raise ValueError(f"Found {duplicate_ids} duplicate ClinVar IDs; resolve before evaluation")
    clean.to_csv(CLEAN, index=False)

    binary = clean[clean["label"].isin(["Benign", "Pathogenic"])].copy().reset_index(drop=True)
    y = (binary["label"] == "Pathogenic").astype(np.int8).to_numpy()
    groups = (
        binary["variation_name"].fillna("").astype(str).str.strip()
        .where(lambda s: s.ne(""), "clinvar:" + binary["clinvar_id"].astype(str))
        .to_numpy()
    )

    splitter = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=RANDOM_STATE)
    train_idx, test_idx = next(splitter.split(np.zeros(len(y)), y, groups))
    train_groups = set(groups[train_idx])
    test_groups = set(groups[test_idx])
    overlap = train_groups & test_groups
    if overlap:
        raise RuntimeError(f"Variant groups leaked across the split: {len(overlap)}")

    train = binary.iloc[train_idx].reset_index(drop=True)
    test = binary.iloc[test_idx].reset_index(drop=True)
    manifest = binary[["clinvar_id", "variation_name", "label"]].copy()
    manifest["split"] = "train"
    manifest.loc[test_idx, "split"] = "test"
    manifest.to_csv(MANIFEST, index=False)

    length_train = pd.to_numeric(train["variant_length"], errors="coerce").clip(lower=1.0)
    start_train = pd.to_numeric(train["start_grch38"], errors="coerce")
    length_median = float(length_train.dropna().median())
    start_median = float(start_train.dropna().median())
    type_vocab = sorted(train["variant_type"].fillna("unknown").astype(str).str.strip().replace("", "unknown").unique())
    consequence_vocab = sorted(set().union(*(consequence_tokens(v) for v in train["molecular_consequence"])))

    def encode(frame: pd.DataFrame) -> np.ndarray:
        length = pd.to_numeric(frame["variant_length"], errors="coerce").clip(lower=1.0)
        start = pd.to_numeric(frame["start_grch38"], errors="coerce")
        numeric = np.column_stack([
            np.log1p(length.fillna(length_median).to_numpy(dtype=float)),
            start.fillna(start_median).to_numpy(dtype=float),
        ])
        types = frame["variant_type"].fillna("unknown").astype(str).str.strip().replace("", "unknown")
        type_matrix = np.column_stack([(types == value).to_numpy(dtype=float) for value in type_vocab])
        token_rows = [consequence_tokens(value) for value in frame["molecular_consequence"]]
        consequence_matrix = np.asarray(
            [[float(value in tokens) for value in consequence_vocab] for tokens in token_rows],
            dtype=float,
        )
        return np.column_stack([numeric, type_matrix, consequence_matrix])

    X_train = encode(train)
    X_test = encode(test)
    y_train = y[train_idx]
    y_test = y[test_idx]
    rows = []

    full_scaler = StandardScaler().fit(X_train)
    lr = LogisticRegression(max_iter=1000, random_state=RANDOM_STATE).fit(
        full_scaler.transform(X_train), y_train
    )
    rows.append(metric_row("Classical Logistic Regression (clean features)", y_test, lr.predict(full_scaler.transform(X_test))))

    rf = RandomForestClassifier(n_estimators=200, random_state=RANDOM_STATE, n_jobs=-1).fit(X_train, y_train)
    rows.append(metric_row("Classical Random Forest (clean features)", y_test, rf.predict(X_test)))

    for n_qubits in (4, 6, 8):
        scaled = StandardScaler().fit(X_train)
        Xtr_scaled = scaled.transform(X_train)
        Xte_scaled = scaled.transform(X_test)
        pca = PCA(n_components=n_qubits, random_state=RANDOM_STATE).fit(Xtr_scaled)
        Xtr_pca = pca.transform(Xtr_scaled)
        Xte_pca = pca.transform(Xte_scaled)
        angle_scaler = MinMaxScaler(feature_range=(0.0, 1.2)).fit(Xtr_pca)
        Xtr_q = angle_scaler.transform(Xtr_pca)
        Xte_q = angle_scaler.transform(Xte_pca)

        classical = SVC(kernel="rbf", C=1.0, random_state=RANDOM_STATE).fit(Xtr_q, y_train)
        rows.append(metric_row(f"Classical RBF SVM ({n_qubits} PCA)", y_test, classical.predict(Xte_q)))

        fmap = make_feature_map(n_qubits, reps=1)
        states_train = encode_statevectors(Xtr_q, fmap)
        states_test = encode_statevectors(Xte_q, fmap)
        kernel_train = quantum_kernel_matrix(states_train, states_train)
        kernel_test = quantum_kernel_matrix(states_test, states_train)
        qsvc = SVC(kernel="precomputed", C=1.0, random_state=RANDOM_STATE).fit(kernel_train, y_train)
        rows.append(metric_row(f"Ideal QSVC ({n_qubits} qubits)", y_test, qsvc.predict(kernel_test)))

        if args.noise_sim and n_qubits == 6:
            if not 1 <= args.noise_samples <= len(y_test):
                raise ValueError("--noise-samples must be between 1 and the test fold size")
            sample_indices = np.random.default_rng(RANDOM_STATE).choice(
                len(y_test), size=args.noise_samples, replace=False
            )
            load_dotenv(ROOT / ".env")
            token = os.getenv("IBM_QUANTUM_API_KEY")
            instance = os.getenv("IBM_QUANTUM_CRN")
            if not token or not instance:
                raise RuntimeError("IBM account settings are needed to read calibration data")
            from qiskit_ibm_runtime import QiskitRuntimeService
            from qiskit_aer import AerSimulator
            from qiskit_aer.noise import NoiseModel
            from qiskit import QuantumCircuit
            from qiskit.transpiler.preset_passmanagers import generate_preset_pass_manager

            service = QiskitRuntimeService(
                channel="ibm_quantum_platform", token=token, instance=instance
            )
            backend = service.backend(args.noise_backend)
            noise_model = NoiseModel.from_backend(backend)
            simulator = AerSimulator(noise_model=noise_model, method="matrix_product_state")
            support = qsvc.support_
            support_angles = Xtr_q[support]
            sample_angles = Xte_q[sample_indices]
            checkpoint = ROOT / "results" / "ncbi_aer_6q_checkpoint.npz"
            kernel_noisy = np.full((len(sample_indices), len(support)), np.nan, dtype=float)
            if checkpoint.exists():
                with np.load(checkpoint) as saved:
                    same_run = (
                        int(saved["shots"]) == args.shots
                        and np.array_equal(saved["sample_indices"], sample_indices)
                        and np.array_equal(saved["support_indices"], support)
                        and saved["probabilities"].shape == kernel_noisy.shape
                    )
                    if same_run:
                        kernel_noisy[:] = saved["probabilities"]
                        print(f"  Resuming from checkpoint: {np.isfinite(kernel_noisy).sum()}/{kernel_noisy.size} circuits already cached")
                    else:
                        print("  Existing Aer checkpoint does not match this run; starting a fresh checkpoint")
            pending_positions = np.flatnonzero(~np.isfinite(kernel_noisy.ravel()))
            params = list(fmap.parameters)
            pass_manager = generate_preset_pass_manager(
                backend=backend, optimization_level=1
            )
            batch_size = 300
            for start in range(0, len(pending_positions), batch_size):
                positions = pending_positions[start : start + batch_size]
                circuits = []
                for position in positions:
                    i, j = divmod(int(position), len(support))
                    x = sample_angles[i]
                    sv = support_angles[j]
                    left = fmap.assign_parameters(dict(zip(params, x)))
                    right = fmap.assign_parameters(dict(zip(params, sv)))
                    qc = QuantumCircuit(n_qubits)
                    qc.compose(left, inplace=True)
                    qc.compose(right.inverse(), inplace=True)
                    qc.measure_all()
                    circuits.append(qc)
                isa = [pass_manager.run(qc) for qc in circuits]
                output = simulator.run(isa, shots=args.shots).result()
                for position, counts in zip(positions, output.get_counts()):
                    kernel_noisy.flat[int(position)] = counts.get("0" * n_qubits, 0) / sum(counts.values())
                np.savez_compressed(
                    checkpoint,
                    probabilities=kernel_noisy,
                    shots=np.asarray(args.shots),
                    sample_indices=sample_indices,
                    support_indices=support,
                )
                print(f"  Aer noisy simulator circuits: {np.isfinite(kernel_noisy).sum()}/{kernel_noisy.size}")
            pred_noisy = (kernel_noisy @ qsvc.dual_coef_[0] + qsvc.intercept_[0] > 0).astype(int)
            y_sample = y_test[sample_indices]
            sample_classical = classical.predict(sample_angles)
            rows.append(metric_row("IBM-noise Aer QSVC (6q; sample)", y_sample, pred_noisy))
            rows.append(metric_row("Classical RBF SVM (6 PCA; same sample)", y_sample, sample_classical))
            print(f"\nIBM-noise Aer sample ({len(sample_indices)} items, {args.shots} shots):")
            print(f"  Noisy 6-qubit QSVC: {accuracy_score(y_sample, pred_noisy):.4%}")
            print(f"  Classical 6-PCA RBF: {accuracy_score(y_sample, sample_classical):.4%}")
            print(f"  Aer checkpoint: {checkpoint}")

    result = pd.DataFrame(rows)
    result.to_csv(RESULTS, index=False)

    print(f"Raw records: {before}; exact duplicate rows removed: {exact_duplicates}; clean records kept: {len(clean)}")
    print(f"Binary records: {len(binary)} ({int((y == 0).sum())} benign, {int(y.sum())} pathogenic); Other records preserved in clean copy: {int((clean['label'] == 'Other').sum())}")
    print(f"Grouped split: {len(train)} train / {len(test)} test; duplicate-name overlap: {len(overlap)}")
    print(f"Train labels: benign={int((y_train == 0).sum())}, pathogenic={int(y_train.sum())}; test labels: benign={int((y_test == 0).sum())}, pathogenic={int(y_test.sum())}")
    print(f"Features: {X_train.shape[1]}; numeric imputation medians and category vocabularies fitted on train only")
    print("\nLocal dry-run accuracy (ideal statevector simulator; no IBM jobs submitted):")
    print(result[["Model", "Accuracy", "F1"]].to_string(index=False, float_format=lambda x: f"{x:.4f}"))
    print(f"\nClean dataset: {CLEAN}")
    print(f"Split manifest: {MANIFEST}")
    print(f"Dry-run metrics: {RESULTS}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
