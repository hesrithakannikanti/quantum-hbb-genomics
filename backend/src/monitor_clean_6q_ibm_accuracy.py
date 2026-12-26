"""Report accuracy on fully measured rows of the active 6q IBM QSVC run."""
from __future__ import annotations

import time
from pathlib import Path

import numpy as np
from sklearn.metrics import accuracy_score
from sklearn.svm import SVC

from run_clean_6q_ibm_qsvc import CHECKPOINT, prepare, N_QUBITS, RANDOM_STATE
from train_ncbi_qsvc_vqc import encode_statevectors, make_feature_map, quantum_kernel_matrix


def main() -> None:
    _, _, Xtr_q, Xte_q, y_train, y_test, test_indices = prepare()
    fmap = make_feature_map(N_QUBITS, reps=1)
    train_states = encode_statevectors(Xtr_q, fmap)
    model = SVC(kernel="precomputed", C=1.0, random_state=RANDOM_STATE)
    model.fit(quantum_kernel_matrix(train_states, train_states), y_train)
    support = model.support_
    classical = SVC(kernel="rbf", C=1.0, random_state=RANDOM_STATE).fit(Xtr_q, y_train)
    y = y_test[test_indices]
    previous = None
    print("Live accuracy uses only test rows with every support-vector circuit measured.", flush=True)
    while True:
        try:
            with np.load(CHECKPOINT) as z:
                kernel = z["kernel"].copy()
                same_run = np.array_equal(z["test_indices"], test_indices) and np.array_equal(z["support_indices"], support)
                posted_ru = float(z["actual_ru"])
        except (FileNotFoundError, OSError, ValueError):
            time.sleep(3)
            continue
        if not same_run:
            raise RuntimeError("Checkpoint does not match the current split/model")
        done = np.isfinite(kernel).all(axis=1)
        n = int(done.sum())
        if n:
            pred = (kernel[done] @ model.dual_coef_[0] + model.intercept_[0] > 0).astype(int)
            classical_pred = classical.predict(Xte_q[test_indices][done])
            result = (n, int((pred == y[done]).sum()), int((classical_pred == y[done]).sum()), posted_ru)
            if result != previous:
                print(f"Complete rows: {n}/48 | IBM partial accuracy: {accuracy_score(y[done], pred):.2%} "
                      f"({result[1]}/{n}) | classical same-rows: {accuracy_score(y[done], classical_pred):.2%} "
                      f"({result[2]}/{n}) | posted RU: {posted_ru:.6f}", flush=True)
                previous = result
        if n == len(test_indices):
            print("All sample rows complete; this is the overall 48-item accuracy.", flush=True)
            break
        time.sleep(3)


if __name__ == "__main__":
    main()
