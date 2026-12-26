"""Read-only diagnosis of the recent 8-qubit IBM QSVC pilot."""
from __future__ import annotations

import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from dotenv import load_dotenv
from sklearn.decomposition import PCA
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import MinMaxScaler, StandardScaler
from sklearn.svm import SVC

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from train_ncbi_qsvc_vqc import (  # noqa: E402
    DATA_PATH,
    encode_statevectors,
    load_clinvar_hbb,
    make_feature_map,
    quantum_kernel_matrix,
)


def main():
    load_dotenv(ROOT / ".env")
    X_df, y, _ = load_clinvar_hbb(DATA_PATH)
    X = X_df.to_numpy(dtype=np.float64)
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, stratify=y, random_state=42
    )
    test_indices = np.random.default_rng(42).choice(len(y_test), size=48, replace=False)

    scaler = StandardScaler().fit(X_train)
    pca = PCA(n_components=8, random_state=42).fit(scaler.transform(X_train))
    angle_scaler = MinMaxScaler(feature_range=(0.0, 1.2)).fit(
        pca.transform(scaler.transform(X_train))
    )
    Xq_train = angle_scaler.transform(pca.transform(scaler.transform(X_train)))
    Xq_test = angle_scaler.transform(pca.transform(scaler.transform(X_test[test_indices])))

    feature_map = make_feature_map(8, reps=1)
    states_train = encode_statevectors(Xq_train, feature_map)
    states_test = encode_statevectors(Xq_test, feature_map)
    K_train = quantum_kernel_matrix(states_train, states_train)
    qsvc = SVC(kernel="precomputed", C=1.0, random_state=42).fit(K_train, y_train)
    support = qsvc.support_
    ideal = quantum_kernel_matrix(states_test, states_train[support])

    token = os.getenv("IBM_QUANTUM_API_KEY")
    instance = os.getenv("IBM_QUANTUM_CRN")
    if not token or not instance:
        raise RuntimeError("IBM account settings are missing")
    from qiskit_ibm_runtime import QiskitRuntimeService

    service = QiskitRuntimeService(
        channel="ibm_quantum_platform", token=token, instance=instance
    )
    cutoff = datetime(2026, 12, 22, 18, 4, tzinfo=timezone.utc)
    jobs = [j for j in service.jobs(limit=50) if j.creation_date >= cutoff]
    jobs.sort(key=lambda j: j.creation_date)
    if len(jobs) != 27:
        raise RuntimeError(f"Expected 27 pilot batches; found {len(jobs)}")

    hardware_flat = []
    posted_ru = 0.0
    for job in jobs:
        if str(job.status()).endswith("DONE"):
            posted_ru += float(job.metrics().get("usage", {}).get("value") or 0.0)
        else:
            raise RuntimeError("A pilot batch is not complete yet")
        for pub in job.result():
            counts = pub.data.meas.get_counts()
            hardware_flat.append(counts.get("0" * 8, 0) / sum(counts.values()))

    if len(hardware_flat) != ideal.size:
        raise RuntimeError(f"Expected {ideal.size} kernel results; found {len(hardware_flat)}")
    hardware = np.asarray(hardware_flat).reshape(ideal.shape)
    actual = y_test[test_indices]
    pred = (hardware @ qsvc.dual_coef_[0] + qsvc.intercept_[0] > 0).astype(int)
    ideal_pred = qsvc.predict(quantum_kernel_matrix(states_test, states_train))

    rng = np.random.default_rng(2028)
    shot_only = []
    for _ in range(200):
        sampled = rng.binomial(64, ideal) / 64.0
        sampled_pred = (sampled @ qsvc.dual_coef_[0] + qsvc.intercept_[0] > 0).astype(int)
        shot_only.append(float(np.mean(sampled_pred == actual)))

    print(f"Pilot batches: {len(jobs)}; hardware circuits: {len(hardware_flat):,}; posted RUs: {posted_ru:.6f}")
    print(f"Accuracy: ideal QSVC={np.mean(ideal_pred == actual):.4%}; IBM QSVC={np.mean(pred == actual):.4%}")
    print(f"64-shot sampling-only mean accuracy: {np.mean(shot_only):.4%}")
    print(f"Kernel error: MAE={np.mean(np.abs(hardware - ideal)):.4f}; RMSE={np.sqrt(np.mean((hardware - ideal) ** 2)):.4f}; mean shift={np.mean(hardware - ideal):+.4f}")
    print(f"Kernel correlation: {np.corrcoef(ideal.ravel(), hardware.ravel())[0, 1]:.4f}")


if __name__ == "__main__":
    main()
