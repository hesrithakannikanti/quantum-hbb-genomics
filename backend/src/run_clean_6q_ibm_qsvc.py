"""Run a budget-gated six-qubit IBM QSVC pilot on the cleaned grouped split.

The exact statevector QSVC is trained locally. IBM hardware estimates the
held-out-to-support-vector kernel for a fixed random sample of 48 held-out
variants. Results and RU usage are checkpointed after each batch.
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path

import numpy as np
import pandas as pd
from dotenv import load_dotenv
from sklearn.decomposition import PCA
from sklearn.metrics import accuracy_score
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.preprocessing import MinMaxScaler, StandardScaler
from sklearn.svm import SVC

from qiskit import QuantumCircuit
from qiskit.transpiler.preset_passmanagers import generate_preset_pass_manager
from qiskit_ibm_runtime import QiskitRuntimeService, SamplerV2

ROOT = Path(__file__).resolve().parents[1]
CLEAN_DATA = ROOT / "data" / "clinvar_hbb" / "ncbi_clinvar_hbb_clean.csv"
CHECKPOINT = ROOT / "results" / "ncbi_clean_6q_ibm_checkpoint.npz"
PREDICTIONS = ROOT / "results" / "ncbi_clean_6q_ibm_predictions.csv"
SUMMARY = ROOT / "results" / "ncbi_clean_6q_ibm_summary.csv"
N_QUBITS = 6
RANDOM_STATE = 42
TEST_SAMPLES = 48
SHOTS = 64
BATCH_SIZE = 300
RU_CAP = 6.40
MEASURED_FULL_BATCH_RU = 0.128617


def consequence_tokens(value) -> set[str]:
    if pd.isna(value):
        return set()
    return {token.strip() for token in str(value).split(";") if token.strip()}


def prepare():
    df = pd.read_csv(CLEAN_DATA)
    df = df[df["label"].isin(["Benign", "Pathogenic"])].copy().reset_index(drop=True)
    y = (df["label"] == "Pathogenic").astype(np.int8).to_numpy()
    groups = (
        df["variation_name"].fillna("").astype(str).str.strip()
        .where(lambda s: s.ne(""), "clinvar:" + df["clinvar_id"].astype(str))
        .to_numpy()
    )
    split = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=RANDOM_STATE)
    train_idx, test_idx = next(split.split(np.zeros(len(y)), y, groups))
    if set(groups[train_idx]) & set(groups[test_idx]):
        raise RuntimeError("Variant-name group leakage detected")
    train = df.iloc[train_idx].reset_index(drop=True)
    test = df.iloc[test_idx].reset_index(drop=True)
    y_train, y_test = y[train_idx], y[test_idx]

    length_train = pd.to_numeric(train["variant_length"], errors="coerce").clip(lower=1.0)
    start_train = pd.to_numeric(train["start_grch38"], errors="coerce")
    length_median = float(length_train.dropna().median())
    start_median = float(start_train.dropna().median())
    type_vocab = sorted(train["variant_type"].fillna("unknown").astype(str).str.strip().replace("", "unknown").unique())
    consequence_vocab = sorted(set().union(*(consequence_tokens(v) for v in train["molecular_consequence"])))

    def encode(frame):
        length = pd.to_numeric(frame["variant_length"], errors="coerce").clip(lower=1.0)
        start = pd.to_numeric(frame["start_grch38"], errors="coerce")
        numeric = np.column_stack([
            np.log1p(length.fillna(length_median).to_numpy(float)),
            start.fillna(start_median).to_numpy(float),
        ])
        types = frame["variant_type"].fillna("unknown").astype(str).str.strip().replace("", "unknown")
        type_matrix = np.column_stack([(types == value).to_numpy(float) for value in type_vocab])
        tokens = [consequence_tokens(v) for v in frame["molecular_consequence"]]
        consequence_matrix = np.asarray(
            [[float(value in row) for value in consequence_vocab] for row in tokens], dtype=float
        )
        return np.column_stack([numeric, type_matrix, consequence_matrix])

    X_train, X_test = encode(train), encode(test)
    scaler = StandardScaler().fit(X_train)
    pca = PCA(n_components=N_QUBITS, random_state=RANDOM_STATE).fit(scaler.transform(X_train))
    angle = MinMaxScaler(feature_range=(0.0, 1.2)).fit(pca.transform(scaler.transform(X_train)))
    Xtr_q = angle.transform(pca.transform(scaler.transform(X_train)))
    Xte_q = angle.transform(pca.transform(scaler.transform(X_test)))
    test_indices = np.random.default_rng(RANDOM_STATE).choice(len(y_test), TEST_SAMPLES, replace=False)
    return train_idx, test_idx, Xtr_q, Xte_q, y_train, y_test, test_indices


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--submit", action="store_true", help="submit after the local preflight and budget checks")
    parser.add_argument("--max-ru", type=float, default=RU_CAP)
    args = parser.parse_args()

    load_dotenv(ROOT / ".env")
    train_idx, test_idx, Xtr_q, Xte_q, y_train, y_test, test_indices = prepare()
    feature_map = None
    from train_ncbi_qsvc_vqc import encode_statevectors, make_feature_map, quantum_kernel_matrix
    feature_map = make_feature_map(N_QUBITS, reps=1)
    states_train = encode_statevectors(Xtr_q, feature_map)
    K_train = quantum_kernel_matrix(states_train, states_train)
    qsvc = SVC(kernel="precomputed", C=1.0, random_state=RANDOM_STATE).fit(K_train, y_train)
    support = qsvc.support_
    support_states = states_train[support]
    sample_states = encode_statevectors(Xte_q[test_indices], feature_map)
    ideal_kernel = quantum_kernel_matrix(sample_states, support_states)
    ideal_predictions = (ideal_kernel @ qsvc.dual_coef_[0] + qsvc.intercept_[0] > 0).astype(int)
    sample_y = y_test[test_indices]

    rbf = SVC(kernel="rbf", C=1.0, random_state=RANDOM_STATE).fit(Xtr_q, y_train)
    classical_predictions = rbf.predict(Xte_q[test_indices])
    print(f"Clean grouped split: {len(train_idx)} train / {len(test_idx)} test, no group overlap")
    print(f"Fixed evaluation sample: {len(test_indices)}; training support vectors: {len(support)}")
    print(f"Same-sample classical 6-PCA RBF accuracy: {accuracy_score(sample_y, classical_predictions):.4%}")
    print(f"Same-sample ideal 6-qubit QSVC accuracy: {accuracy_score(sample_y, ideal_predictions):.4%}")
    n_circuits = len(test_indices) * len(support)
    n_batches = int(np.ceil(n_circuits / BATCH_SIZE))
    estimate = n_batches * MEASURED_FULL_BATCH_RU
    print(f"Hardware work: {n_circuits:,} circuits, {SHOTS} shots, up to {n_batches} batches")
    print(f"Estimated usage: {estimate:.3f} RUs using the measured 0.128617 RU/full-batch rate; cap {args.max_ru:.2f}")

    if estimate > args.max_ru:
        raise RuntimeError("Preflight estimate exceeds the RU cap; no job submitted")
    if not args.submit:
        print("No job submitted (preflight mode).")
        return 0

    token, instance = os.getenv("IBM_QUANTUM_API_KEY"), os.getenv("IBM_QUANTUM_CRN")
    if not token or not instance:
        raise RuntimeError("IBM account settings are missing")
    service = QiskitRuntimeService(channel="ibm_quantum_platform", token=token, instance=instance)
    backend = service.backend("ibm_fez")
    status = backend.status()
    if not status.operational or backend.num_qubits < N_QUBITS:
        raise RuntimeError("IBM backend is not operational or has too few qubits")
    max_circuits = int(backend.configuration().max_experiments)
    if max_circuits < 1:
        raise RuntimeError("IBM circuit limit is unavailable")
    print(f"Backend: {backend.name}; IBM max circuits per job: {max_circuits}")

    kernel_hw = np.full((len(test_indices), len(support)), np.nan, dtype=float)
    total_actual_ru = 0.0
    if CHECKPOINT.exists():
        with np.load(CHECKPOINT) as saved:
            compatible = (
                int(saved["shots"]) == SHOTS
                and np.array_equal(saved["test_indices"], test_indices)
                and np.array_equal(saved["support_indices"], support)
                and saved["kernel"].shape == kernel_hw.shape
            )
            if compatible:
                kernel_hw[:] = saved["kernel"]
                total_actual_ru = float(saved["actual_ru"])
                print(f"Loaded checkpoint: {np.isfinite(kernel_hw).sum()}/{n_circuits} circuits, {total_actual_ru:.6f} RUs posted")
            else:
                print("Checkpoint does not match this split/model; refusing to mix results")
                raise RuntimeError("Incompatible IBM QSVC checkpoint")

    pass_manager = generate_preset_pass_manager(backend=backend, optimization_level=1)
    sampler = SamplerV2(mode=backend)
    missing = np.flatnonzero(~np.isfinite(kernel_hw.ravel()))
    for batch_no, start in enumerate(range(0, len(missing), max_circuits), start=1):
        positions = missing[start : start + max_circuits]
        remaining = len(missing) - start
        remaining_batches = int(np.ceil(remaining / max_circuits))
        projected_total = total_actual_ru + remaining_batches * MEASURED_FULL_BATCH_RU
        if projected_total > args.max_ru:
            raise RuntimeError(
                f"Stopped before next batch: projected {projected_total:.3f} RUs exceeds cap; "
                f"{total_actual_ru:.3f} RUs already posted"
            )

        circuits = []
        params = list(feature_map.parameters)
        for position in positions:
            i, j = divmod(int(position), len(support))
            x = Xte_q[test_indices[i]]
            sv = Xtr_q[support[j]]
            left = feature_map.assign_parameters(dict(zip(params, x)))
            right = feature_map.assign_parameters(dict(zip(params, sv)))
            qc = QuantumCircuit(N_QUBITS)
            qc.compose(left, inplace=True)
            qc.compose(right.inverse(), inplace=True)
            qc.measure_all()
            circuits.append(qc)

        isa = [pass_manager.run(qc) for qc in circuits]
        job = sampler.run(isa, shots=SHOTS)
        print(f"Submitted batch {batch_no} ({len(positions)} circuits); status={job.status()}")
        result = job.result()
        counts_list = [pub.data.meas.get_counts() for pub in result]
        for position, counts in zip(positions, counts_list):
            kernel_hw.flat[int(position)] = counts.get("0" * N_QUBITS, 0) / sum(counts.values())
        usage = job.metrics().get("usage", {}).get("value")
        if usage is None:
            raise RuntimeError("IBM did not return usage for the completed batch; stopping before another submission")
        total_actual_ru += float(usage)
        np.savez_compressed(
            CHECKPOINT,
            kernel=kernel_hw,
            shots=np.asarray(SHOTS),
            test_indices=test_indices,
            support_indices=support,
            actual_ru=np.asarray(total_actual_ru),
        )
        print(f"Completed batch {batch_no}; batch RU={float(usage):.6f}; cumulative RU={total_actual_ru:.6f}")

    pred_hardware = (kernel_hw @ qsvc.dual_coef_[0] + qsvc.intercept_[0] > 0).astype(int)
    summary = pd.DataFrame([
        {"Model": "Classical RBF SVM (6 PCA)", "Accuracy": accuracy_score(sample_y, classical_predictions)},
        {"Model": "Ideal QSVC (6 qubits)", "Accuracy": accuracy_score(sample_y, ideal_predictions)},
        {"Model": "IBM QSVC (6 qubits)", "Accuracy": accuracy_score(sample_y, pred_hardware)},
    ])
    summary.to_csv(SUMMARY, index=False)
    pd.DataFrame({
        "Test_Index": test_indices,
        "Actual": sample_y,
        "Classical_Prediction": classical_predictions,
        "Ideal_QSVC_Prediction": ideal_predictions,
        "IBM_QSVC_Prediction": pred_hardware,
    }).to_csv(PREDICTIONS, index=False)
    print(f"Hardware QSVC accuracy: {accuracy_score(sample_y, pred_hardware):.4%}")
    print(f"Total IBM usage: {total_actual_ru:.6f} RUs")
    print(f"Saved predictions: {PREDICTIONS}")
    print(f"Saved comparison: {SUMMARY}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
