from __future__ import annotations

from typing import Any

import numpy as np
from qiskit import QuantumCircuit
from qiskit.transpiler.preset_passmanagers import generate_preset_pass_manager
from qiskit_ibm_runtime import QiskitRuntimeService, SamplerV2


class QuantumHardwareError(Exception):
    """Raised when IBM Quantum connection or job execution fails."""


def _make_service(api_key: str, instance_crn: str) -> QiskitRuntimeService:
    return QiskitRuntimeService(
        channel="ibm_quantum_platform",
        token=api_key,
        instance=instance_crn,
    )


def verify_ibm_backend(
    api_key: str, instance_crn: str, backend_name: str, min_qubits: int = 6
) -> dict[str, Any]:
    try:
        service = _make_service(api_key, instance_crn)
        backend = service.backend(backend_name)
        status = backend.status()
        config = backend.configuration()
        max_exp = int(getattr(config, "max_experiments", 0) or 0)
        return {
            "backend_name": backend.name,
            "operational": bool(status.operational),
            "pending_jobs": int(getattr(status, "pending_jobs", 0) or 0),
            "num_qubits": int(backend.num_qubits),
            "max_experiments": max_exp,
            "status_msg": str(getattr(status, "status_msg", "") or ""),
            "ready": bool(status.operational and backend.num_qubits >= min_qubits),
        }
    except Exception as exc:
        raise QuantumHardwareError(
            f"Could not connect to IBM backend '{backend_name}': {exc}"
        ) from exc


def submit_qsvc_job(
    api_key: str,
    instance_crn: str,
    backend_name: str,
    circuits: list[QuantumCircuit],
    shots: int,
    min_qubits: int = 6,
) -> dict[str, Any]:
    try:
        service = _make_service(api_key, instance_crn)
        backend = service.backend(backend_name)
        status = backend.status()
        if not status.operational or backend.num_qubits < min_qubits:
            raise QuantumHardwareError(
                f"Backend '{backend.name}' is not operational or has fewer than {min_qubits} qubits."
            )
        max_circuits = int(backend.configuration().max_experiments)
        if len(circuits) > max_circuits:
            raise QuantumHardwareError(
                f"Circuit count ({len(circuits)}) exceeds backend limit ({max_circuits})."
            )
        pass_manager = generate_preset_pass_manager(
            backend=backend, optimization_level=1
        )
        isa_circuits = [pass_manager.run(qc) for qc in circuits]
        sampler = SamplerV2(mode=backend)
        job = sampler.run(isa_circuits, shots=shots)
        return {
            "ibm_job_id": str(job.job_id()),
            "backend_name": backend.name,
            "ibm_status": str(job.status()),
        }
    except QuantumHardwareError:
        raise
    except Exception as exc:
        raise QuantumHardwareError(f"IBM job submission failed: {exc}") from exc


def poll_qsvc_job(
    api_key: str, instance_crn: str, ibm_job_id: str, n_qubits: int = 6
) -> dict[str, Any]:
    try:
        service = _make_service(api_key, instance_crn)
        job = service.job(ibm_job_id)
        ibm_status = str(job.status()).upper()

        if ibm_status in ("QUEUED", "INITIALIZING", "VALIDATING"):
            return {"status": "queued", "ibm_status": ibm_status}
        if ibm_status == "RUNNING":
            return {"status": "running", "ibm_status": ibm_status}
        if ibm_status in ("CANCELLED", "CANCELED"):
            usage_val = _read_usage(job)
            return {
                "status": "cancelled",
                "ibm_status": ibm_status,
                "ru_used": usage_val,
            }
        if ibm_status == "ERROR":
            usage_val = _read_usage(job)
            return {
                "status": "failed",
                "ibm_status": ibm_status,
                "ru_used": usage_val,
                "error_message": str(job.error_message() or "IBM Quantum job failed."),
            }

        result = job.result()
        zero_state = "0" * n_qubits
        kernel_vals: list[float] = []
        for pub in result:
            counts = pub.data.meas.get_counts()
            total = sum(counts.values())
            kernel_vals.append(float(counts.get(zero_state, 0)) / total if total else 0.0)

        usage_val = _read_usage(job)
        metrics_raw = {}
        try:
            metrics_raw = job.metrics() or {}
        except Exception:
            metrics_raw = {}

        return {
            "status": "completed",
            "ibm_status": ibm_status,
            "kernel_vector": np.asarray(kernel_vals, dtype=float),
            "ru_used": usage_val,
            "ibm_metrics": _json_safe(metrics_raw),
        }
    except Exception as exc:
        raise QuantumHardwareError(f"Could not read IBM job '{ibm_job_id}': {exc}") from exc


def _read_usage(job) -> float | None:
    try:
        usage = job.metrics().get("usage", {}).get("value")
        return float(usage) if usage is not None else None
    except Exception:
        return None


def _json_safe(value: Any) -> Any:
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    return str(value)
