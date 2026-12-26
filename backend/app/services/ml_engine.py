from __future__ import annotations

import math
import threading
import time
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd
from qiskit import QuantumCircuit
from qiskit.quantum_info import Statevector
from sklearn.decomposition import PCA
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.preprocessing import MinMaxScaler, StandardScaler
from sklearn.svm import SVC

from app.config import BACKEND_ROOT

CLEAN_DATA_PATH = BACKEND_ROOT / "data" / "clinvar_hbb" / "ncbi_clinvar_hbb_clean.csv"
N_QUBITS = 6
ANGLE_MAX = 1.2
RANDOM_STATE = 42
MEASURED_FULL_BATCH_RU = 0.128617
BATCH_REF_CIRCUITS = 300.0
BASE_SHOTS = 64.0


def _consequence_tokens(value: Any) -> set[str]:
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return set()
    return {token.strip() for token in str(value).split(";") if token.strip()}


def _make_zz_feature_map(n_qubits: int, reps: int = 1):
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


def _encode_statevectors(X: np.ndarray, feature_map) -> np.ndarray:
    params = list(feature_map.parameters)
    states = np.empty((len(X), 2**feature_map.num_qubits), dtype=np.complex128)
    for idx, row in enumerate(X):
        bind_map = {param: float(val) for param, val in zip(params, row)}
        states[idx] = Statevector.from_instruction(
            feature_map.assign_parameters(bind_map)
        ).data
    return states


def _quantum_kernel(states_a: np.ndarray, states_b: np.ndarray) -> np.ndarray:
    overlaps = states_a @ states_b.conj().T
    return np.abs(overlaps) ** 2


def _sigmoid(x: float) -> float:
    clamped = max(-20.0, min(20.0, x))
    return 1.0 / (1.0 + math.exp(-clamped))


@dataclass
class _TrainedBundle:
    length_median: float
    start_median: float
    type_vocab: list[str]
    consequence_vocab: list[str]
    scaler: StandardScaler
    pca: PCA
    angle_scaler: MinMaxScaler
    logreg: LogisticRegression
    rf: RandomForestClassifier
    rbf_svm: SVC
    qsvc: SVC
    feature_map: Any
    support_indices: np.ndarray
    support_vectors_q: np.ndarray
    support_states: np.ndarray
    dual_coef: np.ndarray
    intercept: float
    n_train: int
    n_test: int


class HbbModelService:
    """Thread-safe lazy trainer for clean HBB classical & 6-qubit QSVC models."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._bundle: _TrainedBundle | None = None

    def _ensure_loaded(self) -> _TrainedBundle:
        if self._bundle is not None:
            return self._bundle
        with self._lock:
            if self._bundle is not None:
                return self._bundle
            self._bundle = self._train_bundle()
            return self._bundle

    def _train_bundle(self) -> _TrainedBundle:
        if not CLEAN_DATA_PATH.exists():
            raise FileNotFoundError(
                f"Cleaned ClinVar dataset not found at {CLEAN_DATA_PATH}"
            )
        df = pd.read_csv(CLEAN_DATA_PATH)
        df = df[df["label"].isin(["Benign", "Pathogenic"])].copy().reset_index(drop=True)
        y = (df["label"] == "Pathogenic").astype(np.int8).to_numpy()
        groups = (
            df["variation_name"]
            .fillna("")
            .astype(str)
            .str.strip()
            .where(lambda s: s.ne(""), "clinvar:" + df["clinvar_id"].astype(str))
            .to_numpy()
        )
        splitter = StratifiedGroupKFold(
            n_splits=5, shuffle=True, random_state=RANDOM_STATE
        )
        train_idx, test_idx = next(splitter.split(np.zeros(len(y)), y, groups))
        train = df.iloc[train_idx].reset_index(drop=True)
        y_train = y[train_idx]

        length_train = pd.to_numeric(train["variant_length"], errors="coerce").clip(
            lower=1.0
        )
        start_train = pd.to_numeric(train["start_grch38"], errors="coerce")
        length_median = float(length_train.dropna().median())
        start_median = float(start_train.dropna().median())
        type_vocab = sorted(
            train["variant_type"]
            .fillna("unknown")
            .astype(str)
            .str.strip()
            .replace("", "unknown")
            .unique()
        )
        consequence_vocab = sorted(
            set().union(*(_consequence_tokens(v) for v in train["molecular_consequence"]))
        )

        def encode_frame(frame: pd.DataFrame) -> np.ndarray:
            length = pd.to_numeric(frame["variant_length"], errors="coerce").clip(
                lower=1.0
            )
            start = pd.to_numeric(frame["start_grch38"], errors="coerce")
            numeric = np.column_stack(
                [
                    np.log1p(length.fillna(length_median).to_numpy(float)),
                    start.fillna(start_median).to_numpy(float),
                ]
            )
            types = (
                frame["variant_type"]
                .fillna("unknown")
                .astype(str)
                .str.strip()
                .replace("", "unknown")
            )
            type_matrix = np.column_stack(
                [(types == val).to_numpy(float) for val in type_vocab]
            )
            tokens = [_consequence_tokens(v) for v in frame["molecular_consequence"]]
            consequence_matrix = np.asarray(
                [[float(val in row) for val in consequence_vocab] for row in tokens],
                dtype=float,
            )
            return np.column_stack([numeric, type_matrix, consequence_matrix])

        X_train = encode_frame(train)
        scaler = StandardScaler().fit(X_train)
        X_train_scaled = scaler.transform(X_train)
        pca = PCA(n_components=N_QUBITS, random_state=RANDOM_STATE).fit(X_train_scaled)
        X_train_pca = pca.transform(X_train_scaled)
        angle_scaler = MinMaxScaler(feature_range=(0.0, ANGLE_MAX)).fit(X_train_pca)
        X_train_q = angle_scaler.transform(X_train_pca)

        logreg = LogisticRegression(max_iter=1000, random_state=RANDOM_STATE).fit(
            X_train_scaled, y_train
        )
        rf = RandomForestClassifier(
            n_estimators=200, random_state=RANDOM_STATE
        ).fit(X_train, y_train)
        rbf_svm = SVC(
            kernel="rbf", C=1.0, probability=True, random_state=RANDOM_STATE
        ).fit(X_train_q, y_train)

        feature_map = _make_zz_feature_map(N_QUBITS, reps=1)
        states_train = _encode_statevectors(X_train_q, feature_map)
        K_train = _quantum_kernel(states_train, states_train)
        qsvc = SVC(
            kernel="precomputed", C=1.0, probability=True, random_state=RANDOM_STATE
        ).fit(K_train, y_train)

        support = qsvc.support_.copy()
        return _TrainedBundle(
            length_median=length_median,
            start_median=start_median,
            type_vocab=type_vocab,
            consequence_vocab=consequence_vocab,
            scaler=scaler,
            pca=pca,
            angle_scaler=angle_scaler,
            logreg=logreg,
            rf=rf,
            rbf_svm=rbf_svm,
            qsvc=qsvc,
            feature_map=feature_map,
            support_indices=support,
            support_vectors_q=X_train_q[support].copy(),
            support_states=states_train[support].copy(),
            dual_coef=qsvc.dual_coef_[0].copy(),
            intercept=float(qsvc.intercept_[0]),
            n_train=len(train_idx),
            n_test=len(test_idx),
        )

    def _encode_single(
        self, bundle: _TrainedBundle, features: dict[str, Any]
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        vlen = max(1.0, float(features.get("variant_length") or bundle.length_median))
        start = float(
            features["start_grch38"]
            if features.get("start_grch38") is not None
            else bundle.start_median
        )
        vtype = str(features.get("variant_type") or "unknown").strip() or "unknown"
        cons_tokens = _consequence_tokens(features.get("molecular_consequence"))

        numeric = np.array([math.log1p(vlen), start], dtype=float)
        type_vec = np.array([float(vtype == val) for val in bundle.type_vocab], dtype=float)
        cons_vec = np.array(
            [float(val in cons_tokens) for val in bundle.consequence_vocab], dtype=float
        )
        raw_x = np.concatenate([numeric, type_vec, cons_vec]).reshape(1, -1)
        scaled_x = bundle.scaler.transform(raw_x)
        pca_x = bundle.pca.transform(scaled_x)
        angles_x = bundle.angle_scaler.transform(pca_x)
        return raw_x, scaled_x, angles_x

    def estimate_ru(self, n_circuits: int, shots: int) -> float:
        base = (float(n_circuits) / BATCH_REF_CIRCUITS) * MEASURED_FULL_BATCH_RU
        return round(base * (float(shots) / BASE_SHOTS), 6)

    def get_metadata(self) -> dict[str, Any]:
        bundle = self._ensure_loaded()
        n_sv = int(len(bundle.support_indices))
        return {
            "n_qubits": N_QUBITS,
            "n_support_vectors": n_sv,
            "n_features": int(2 + len(bundle.type_vocab) + len(bundle.consequence_vocab)),
            "variant_types": bundle.type_vocab,
            "consequence_vocab": bundle.consequence_vocab,
            "estimated_ru_64_shots": self.estimate_ru(n_sv, 64),
            "estimated_ru_128_shots": self.estimate_ru(n_sv, 128),
            "estimated_ru_256_shots": self.estimate_ru(n_sv, 256),
            "classical_models": [
                {"id": "logistic_regression", "label": "Logistic Regression (full features)"},
                {"id": "random_forest", "label": "Random Forest (full features)"},
                {"id": "rbf_svm_6pca", "label": "RBF SVM (6 PCA features)"},
            ],
            "n_train": bundle.n_train,
            "n_test": bundle.n_test,
        }

    def predict_classical(
        self, features: dict[str, Any], model_name: str
    ) -> dict[str, Any]:
        bundle = self._ensure_loaded()
        t0 = time.perf_counter()
        raw_x, scaled_x, angles_x = self._encode_single(bundle, features)

        if model_name == "logistic_regression":
            prob_path = float(bundle.logreg.predict_proba(scaled_x)[0, 1])
            pred = int(prob_path >= 0.5)
        elif model_name == "random_forest":
            prob_path = float(bundle.rf.predict_proba(raw_x)[0, 1])
            pred = int(prob_path >= 0.5)
        else:
            model_name = "rbf_svm_6pca"
            prob_path = float(bundle.rbf_svm.predict_proba(angles_x)[0, 1])
            pred = int(bundle.rbf_svm.predict(angles_x)[0])

        latency_ms = int(round((time.perf_counter() - t0) * 1000))
        label = "Pathogenic" if pred == 1 else "Benign"
        confidence = prob_path if pred == 1 else (1.0 - prob_path)
        return {
            "model_name": model_name,
            "predicted_label": label,
            "confidence": round(confidence, 5),
            "probability_pathogenic": round(prob_path, 5),
            "latency_ms": latency_ms,
            "details": {
                "angle_features": [round(float(v), 4) for v in angles_x[0]],
                "n_features": int(raw_x.shape[1]),
                "variant_type": str(features.get("variant_type") or "unknown"),
                "variant_length": float(features.get("variant_length") or bundle.length_median),
            },
        }

    def predict_quantum_sim(self, features: dict[str, Any]) -> dict[str, Any]:
        bundle = self._ensure_loaded()
        t0 = time.perf_counter()
        _, _, angles_x = self._encode_single(bundle, features)
        sample_state = _encode_statevectors(angles_x, bundle.feature_map)
        kernel_vec = _quantum_kernel(sample_state, bundle.support_states)[0]
        decision_score = float(kernel_vec @ bundle.dual_coef + bundle.intercept)
        pred = int(decision_score > 0.0)
        prob_path = _sigmoid(decision_score)
        latency_ms = int(round((time.perf_counter() - t0) * 1000))
        label = "Pathogenic" if pred == 1 else "Benign"
        confidence = prob_path if pred == 1 else (1.0 - prob_path)
        return {
            "model_name": "qsvc_6q_statevector",
            "predicted_label": label,
            "confidence": round(confidence, 5),
            "probability_pathogenic": round(prob_path, 5),
            "latency_ms": latency_ms,
            "details": {
                "n_qubits": N_QUBITS,
                "n_support_vectors": int(len(bundle.support_indices)),
                "decision_score": round(decision_score, 6),
                "angle_features": [round(float(v), 4) for v in angles_x[0]],
                "kernel_min": round(float(np.min(kernel_vec)), 6),
                "kernel_mean": round(float(np.mean(kernel_vec)), 6),
                "kernel_max": round(float(np.max(kernel_vec)), 6),
                "kernel_preview": [round(float(v), 4) for v in kernel_vec[:24]],
                "simulator": "exact_statevector",
            },
        }

    def prepare_hardware_circuits(
        self, features: dict[str, Any], shots: int
    ) -> tuple[list[QuantumCircuit], dict[str, Any]]:
        bundle = self._ensure_loaded()
        _, _, angles_x = self._encode_single(bundle, features)
        x_vec = angles_x[0]
        params = list(bundle.feature_map.parameters)
        left = bundle.feature_map.assign_parameters(dict(zip(params, x_vec)))

        circuits: list[QuantumCircuit] = []
        for sv_vec in bundle.support_vectors_q:
            right = bundle.feature_map.assign_parameters(dict(zip(params, sv_vec)))
            qc = QuantumCircuit(N_QUBITS)
            qc.compose(left, inplace=True)
            qc.compose(right.inverse(), inplace=True)
            qc.measure_all()
            circuits.append(qc)

        ideal_sim = self.predict_quantum_sim(features)
        classical_ref = self.predict_classical(features, "rbf_svm_6pca")
        ru_estimated = self.estimate_ru(len(circuits), shots)
        prep_meta = {
            "n_qubits": N_QUBITS,
            "n_circuits": len(circuits),
            "shots": shots,
            "ru_estimated": ru_estimated,
            "angle_features": [round(float(v), 4) for v in x_vec],
            "ideal_reference": {
                "predicted_label": ideal_sim["predicted_label"],
                "decision_score": ideal_sim["details"]["decision_score"],
                "probability_pathogenic": ideal_sim["probability_pathogenic"],
            },
            "classical_reference": {
                "predicted_label": classical_ref["predicted_label"],
                "probability_pathogenic": classical_ref["probability_pathogenic"],
            },
        }
        return circuits, prep_meta

    def score_hardware_kernel(self, kernel_vec: np.ndarray) -> dict[str, Any]:
        bundle = self._ensure_loaded()
        if len(kernel_vec) != len(bundle.dual_coef):
            raise ValueError(
                f"Expected {len(bundle.dual_coef)} kernel values, got {len(kernel_vec)}"
            )
        decision_score = float(kernel_vec @ bundle.dual_coef + bundle.intercept)
        pred = int(decision_score > 0.0)
        prob_path = _sigmoid(decision_score)
        label = "Pathogenic" if pred == 1 else "Benign"
        confidence = prob_path if pred == 1 else (1.0 - prob_path)
        return {
            "predicted_label": label,
            "confidence": round(confidence, 5),
            "probability_pathogenic": round(prob_path, 5),
            "decision_score": round(decision_score, 6),
            "kernel_min": round(float(np.min(kernel_vec)), 6),
            "kernel_mean": round(float(np.mean(kernel_vec)), 6),
            "kernel_max": round(float(np.max(kernel_vec)), 6),
            "kernel_preview": [round(float(v), 4) for v in kernel_vec[:24]],
        }
