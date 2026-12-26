"""Preflight and, when the RU budget permits, compare classical and IBM QSVC.

The hardware path evaluates the same held-out split as the saved 8-qubit
statevector QSVC result. It trains the QSVC on the ideal kernel, then measures
the held-out-to-support-vector kernel on IBM hardware. This makes the hardware
test a genuine quantum-kernel inference run while keeping the QPU workload
limited to the cross-kernel evaluations needed for the test split.

Default mode is preflight only. Pass --submit to submit only when the estimated
usage is within --max-ru. Estimates are empirical and should be treated as a
lower-confidence budget check, not a billing guarantee.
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
from sklearn.metrics import accuracy_score
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import MinMaxScaler, StandardScaler
from sklearn.svm import SVC

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from train_ncbi_qsvc_vqc import (  # noqa: E402
    DATA_PATH,
    encode_statevectors,
    make_feature_map,
    quantum_kernel_matrix,
)

N_QUBITS = 8
RANDOM_STATE = 42
ANGLE_MAX = 1.2
SHOTS = 64
DEFAULT_MAX_RU = 9.80
TEST_SAMPLES = 48
RU_SAFETY_FACTOR = 2.0


def prepare_data():
    X_df, y, _ = __import__("train_ncbi_qsvc_vqc").load_clinvar_hbb(DATA_PATH)
    X = X_df.to_numpy(dtype=np.float64)
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, stratify=y, random_state=RANDOM_STATE
    )

    scaler = StandardScaler()
    pca = PCA(n_components=N_QUBITS, random_state=RANDOM_STATE)
    angles = MinMaxScaler(feature_range=(0.0, ANGLE_MAX))
    Xq_train = angles.fit_transform(pca.fit_transform(scaler.fit_transform(X_train)))
    Xq_test = angles.transform(pca.transform(scaler.transform(X_test)))
    return X_train, X_test, y_train, y_test, Xq_train, Xq_test


def account_and_backend(backend_name: str):
    load_dotenv(ROOT / ".env")
    token = os.getenv("IBM_QUANTUM_API_KEY")
    instance = os.getenv("IBM_QUANTUM_CRN")
    if not token or not instance:
        raise RuntimeError("IBM_QUANTUM_API_KEY and IBM_QUANTUM_CRN must be set in .env")
    from qiskit_ibm_runtime import QiskitRuntimeService

    service = QiskitRuntimeService(
        channel="ibm_quantum_platform", token=token, instance=instance
    )
    backend = service.backend(backend_name)
    status = backend.status()
    if not status.operational:
        raise RuntimeError(f"Backend {backend_name} is not operational")
    if backend.num_qubits < N_QUBITS:
        raise RuntimeError(f"Backend {backend_name} has fewer than {N_QUBITS} qubits")
    return service, backend, status


def calibration_cost_model(service) -> tuple[float, float, str]:
    """Estimate per-job floor and per-circuit cost from completed jobs."""
    records = []
    for job in service.jobs(limit=20):
        try:
            metrics = job.metrics()
            usage = metrics.get("usage", {})
            ru = float(usage["value"])
            circuits = len(job.result())
            if circuits > 0 and ru > 0:
                records.append((circuits, ru, job.backend().name))
        except Exception:
            continue
    single_jobs = [x for x in records if x[0] == 1]
    multi_jobs = [x for x in records if x[0] > 1]
    if not single_jobs or not multi_jobs:
        raise RuntimeError("Need completed one-circuit and multi-circuit IBM jobs for a cost estimate")
    floor_ru = max(x[1] for x in single_jobs)
    circuits, total_ru, backend_name = multi_jobs[0]
    incremental_ru = max(0.0, (total_ru - floor_ru) / (circuits - 1))
    return floor_ru, incremental_ru, backend_name


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--backend", default="ibm_fez")
    parser.add_argument("--max-ru", type=float, default=DEFAULT_MAX_RU)
    parser.add_argument("--test-samples", type=int, default=TEST_SAMPLES)
    parser.add_argument("--shots", type=int, default=SHOTS)
    parser.add_argument("--submit", action="store_true", help="submit only if estimated RUs fit the cap")
    args = parser.parse_args()

    X_train, X_test, y_train, y_test, Xq_train, Xq_test = prepare_data()
    if not 1 <= args.test_samples <= len(y_test):
        raise ValueError(f"--test-samples must be in [1, {len(y_test)}]")
    test_indices = np.random.default_rng(RANDOM_STATE).choice(
        len(y_test), size=args.test_samples, replace=False
    )
    y_test_eval = y_test[test_indices]
    X_test_eval = X_test[test_indices]
    Xq_test_eval = Xq_test[test_indices]
    print(f"Split: {len(y_train)} train / {len(y_test)} held-out; fixed random evaluation subset: {len(y_test_eval)}")

    full_scaler = StandardScaler()
    X_train_scaled = full_scaler.fit_transform(X_train)
    X_test_scaled = full_scaler.transform(X_test)
    lr = LogisticRegression(max_iter=1000, random_state=RANDOM_STATE).fit(X_train_scaled, y_train)
    rf = RandomForestClassifier(n_estimators=200, random_state=RANDOM_STATE, n_jobs=-1).fit(X_train, y_train)
    feature_map = make_feature_map(N_QUBITS, reps=1)
    states_train = encode_statevectors(Xq_train, feature_map)
    K_train = quantum_kernel_matrix(states_train, states_train)
    qsvc = SVC(kernel="precomputed", C=1.0, random_state=RANDOM_STATE).fit(K_train, y_train)
    states_test_eval = encode_statevectors(Xq_test_eval, feature_map)
    K_test_ideal = quantum_kernel_matrix(states_test_eval, states_train)

    classical_pca = SVC(kernel="rbf", C=1.0, random_state=RANDOM_STATE).fit(Xq_train, y_train)

    print("\nAccuracy on identical held-out split:")
    print(f"  Classical Logistic Regression: {accuracy_score(y_test_eval, lr.predict(full_scaler.transform(X_test_eval))):.4%}")
    print(f"  Classical Random Forest:       {accuracy_score(y_test_eval, rf.predict(X_test_eval)):.4%}")
    print(f"  Classical RBF SVM (same 8 PCA): {accuracy_score(y_test_eval, classical_pca.predict(Xq_test_eval)):.4%}")
    print(f"  Ideal 8-qubit QSVC:            {accuracy_score(y_test_eval, qsvc.predict(K_test_ideal)):.4%}")

    support_indices = qsvc.support_
    support_angles = Xq_train[support_indices]
    n_circuits = len(y_test_eval) * len(support_indices)
    print(f"\nPlanned IBM QSVC inference: {n_circuits:,} overlap circuits")
    print(f"  Support vectors: {len(support_indices)}")
    print(f"  Evaluation samples: {len(y_test_eval)}")
    print(f"  Shots per circuit: {args.shots}")

    service, backend, status = account_and_backend(args.backend)
    floor_ru, incremental_ru, calibration_backend = calibration_cost_model(service)
    max_circuits = getattr(backend.configuration(), "max_experiments", None)
    if not max_circuits or max_circuits <= 0:
        raise RuntimeError("IBM did not report a per-job circuit limit; refusing to submit")
    n_jobs = int(np.ceil(n_circuits / max_circuits))
    estimated_ru = (
        n_jobs * floor_ru
        + n_circuits * incremental_ru * (args.shots / 1024.0) * RU_SAFETY_FACTOR
    )
    print(f"  Backend: {backend.name} ({backend.num_qubits} qubits, operational, {status.pending_jobs} queued)")
    print(f"  IBM per-job circuit limit: {max_circuits}; required batches: {n_jobs}")
    print(f"  RU calibration: up to {floor_ru:.5f} RU/job plus {incremental_ru:.6f} RU/circuit at 1024 shots from {calibration_backend} history")
    print(f"  Estimated usage: {estimated_ru:.2f} RUs (shot-scaled, 2x depth safety factor); configured cap: {args.max_ru:.2f} RUs")

    if estimated_ru > args.max_ru:
        print("  Submission: BLOCKED - estimated usage exceeds the RU cap; no QPU job was submitted.")
        return 2
    if not args.submit:
        print("  Submission: not requested; no QPU job was submitted.")
        return 0

    # Build compute-uncompute circuits only after the budget gate passes.
    from qiskit import QuantumCircuit
    from qiskit.transpiler.preset_passmanagers import generate_preset_pass_manager
    from qiskit_ibm_runtime import SamplerV2

    circuits = []
    params = list(feature_map.parameters)
    for x in Xq_test_eval:
        for sv in support_angles:
            left = feature_map.assign_parameters(dict(zip(params, x)))
            right = feature_map.assign_parameters(dict(zip(params, sv)))
            qc = QuantumCircuit(N_QUBITS)
            qc.compose(left, inplace=True)
            qc.compose(right.inverse(), inplace=True)
            qc.measure_all()
            circuits.append(qc)

    pm = generate_preset_pass_manager(backend=backend, optimization_level=1)
    isa = [pm.run(qc) for qc in circuits]
    sampler = SamplerV2(mode=backend)
    result_items = []
    total_actual_ru = 0.0
    for start in range(0, len(isa), max_circuits):
        remaining_jobs = int(np.ceil((len(isa) - start) / max_circuits))
        remaining_circuits = len(isa) - start
        projected_total = (
            total_actual_ru
            + remaining_jobs * floor_ru
            + remaining_circuits * incremental_ru * (args.shots / 1024.0) * RU_SAFETY_FACTOR
        )
        if projected_total > args.max_ru:
            raise RuntimeError(
                f"Stopping before next batch: projected total {projected_total:.2f} RUs "
                f"exceeds cap {args.max_ru:.2f}; {total_actual_ru:.2f} RUs used so far"
            )
        chunk_job = sampler.run(isa[start : start + max_circuits], shots=args.shots)
        print(f"Submitted hardware batch {start // max_circuits + 1}/{n_jobs}; status: {chunk_job.status()}")
        result_items.extend(chunk_job.result())
        total_actual_ru += float(chunk_job.metrics().get("usage", {}).get("value", 0.0))
    kernel_hw = np.empty((len(y_test_eval), len(support_indices)), dtype=float)
    k = 0
    for i in range(len(y_test_eval)):
        for j in range(len(support_indices)):
            counts = result_items[k].data.meas.get_counts()
            total = sum(counts.values())
            zero = counts.get("0" * N_QUBITS, 0)
            kernel_hw[i, j] = zero / total
            k += 1

    decision = kernel_hw @ qsvc.dual_coef_[0] + qsvc.intercept_[0]
    pred_hw = (decision > 0).astype(int)
    print(f"  Hardware QSVC accuracy: {accuracy_score(y_test_eval, pred_hw):.4%}")
    print(f"  Actual total job usage: {total_actual_ru:.4f} RUs across {n_jobs} jobs")
    out = ROOT / "results" / "ncbi_classical_vs_ibm_qsvc.csv"
    pd.DataFrame({"Test_Index": test_indices, "Actual": y_test_eval, "Hardware_Prediction": pred_hw}).to_csv(out, index=False)
    print(f"  Saved held-out hardware predictions: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
