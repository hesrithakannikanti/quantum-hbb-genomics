from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Annotated, Any

import httpx
from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    HTTPException,
    Query,
    Request,
    status,
)

from app.config import Settings, get_settings
from app.dependencies import get_current_user, get_db_client, get_ml_engine
from app.routers.auth import ACCESS_COOKIE_NAME, get_auth_client, verify_origin
from app.schemas.auth import MessageResponse, UserOut
from app.schemas.workspace import (
    ClassificationRunOut,
    ClassifyRequest,
    ClassifyResponse,
    HbbSampleOut,
    ModelMetaOut,
    ProfileOut,
    ProfileUpdateRequest,
    QuantumConnectionCheckOut,
    QuantumCredentialsStatusOut,
    QuantumCredentialsUpsertRequest,
    QuantumJobOut,
    QuantumJobsHistoryOut,
    RuSummaryOut,
    WorkspaceSummaryOut,
)
from app.services.crypto import (
    CryptoError,
    decrypt_secret,
    encrypt_secret,
    mask_secret_hint,
)
from app.services.ml_engine import HbbModelService
from app.services.quantum_hardware import (
    QuantumHardwareError,
    poll_qsvc_job,
    submit_qsvc_job,
    verify_ibm_backend,
)
from app.services.supabase_auth import SupabaseAuthClient, SupabaseAuthError
from app.services.supabase_db import SupabaseDbClient, SupabaseDbError

router = APIRouter()


def _raise_db_error(exc: SupabaseDbError) -> HTTPException:
    return HTTPException(
        status_code=exc.status_code,
        detail={"code": exc.code, "message": exc.message},
    )


def _to_credentials_status(row: dict[str, Any] | None) -> QuantumCredentialsStatusOut:
    if not row:
        return QuantumCredentialsStatusOut(configured=False)
    return QuantumCredentialsStatusOut(
        configured=True,
        provider=str(row.get("provider") or "ibm_quantum_platform"),
        key_hint=row.get("key_hint"),
        preferred_backend=str(row.get("preferred_backend") or "ibm_fez"),
        max_ru_cap=float(row.get("max_ru_cap") or 1.0),
        is_active=bool(row.get("is_active", True)),
        last_verified_at=row.get("last_verified_at"),
        updated_at=row.get("updated_at"),
    )


def _to_ru_summary(row: dict[str, Any]) -> RuSummaryOut:
    return RuSummaryOut(
        ru_budget=float(row.get("ru_budget") or 10.0),
        ru_spent=float(row.get("ru_spent") or 0.0),
        ru_reserved=float(row.get("ru_reserved") or 0.0),
        ru_remaining=float(row.get("ru_remaining") or 0.0),
        total_jobs=int(row.get("total_jobs") or 0),
        completed_jobs=int(row.get("completed_jobs") or 0),
        active_jobs=int(row.get("active_jobs") or 0),
        failed_jobs=int(row.get("failed_jobs") or 0),
    )


def _decrypt_user_credentials(
    row: dict[str, Any], settings: Settings
) -> tuple[str, str]:
    try:
        api_key = decrypt_secret(
            row["encrypted_api_key"], settings.credentials_encryption_key
        )
        instance_crn = decrypt_secret(
            row["encrypted_instance_crn"], settings.credentials_encryption_key
        )
        return api_key, instance_crn
    except CryptoError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={"code": "decryption_failed", "message": str(exc)},
        ) from exc


async def _submit_ibm_job_background(
    *,
    settings: Settings,
    user_id: str,
    run_id: int,
    job_id: int,
    api_key: str,
    instance_crn: str,
    backend_name: str,
    circuits: list[Any],
    shots: int,
    n_qubits: int,
) -> None:
    async with httpx.AsyncClient(timeout=httpx.Timeout(15.0, connect=5.0)) as client:
        db = SupabaseDbClient(http_client=client, settings=settings)
        try:
            submission = await asyncio.to_thread(
                submit_qsvc_job,
                api_key,
                instance_crn,
                backend_name,
                circuits,
                shots,
                n_qubits,
            )
            ibm_job_id = submission["ibm_job_id"]
            mapped_status = (
                "running"
                if "RUNNING" in submission["ibm_status"].upper()
                else "queued"
            )
            await db.update_quantum_job(
                job_id,
                user_id,
                {
                    "ibm_job_id": ibm_job_id,
                    "backend_name": submission["backend_name"],
                    "status": mapped_status,
                },
            )
            await db.update_classification_run(
                run_id,
                user_id,
                {
                    "ibm_backend": submission["backend_name"],
                    "ibm_job_ids": [ibm_job_id],
                    "status": mapped_status,
                },
            )
        except Exception as exc:
            err_msg = str(exc)[:500]
            try:
                await db.update_quantum_job(
                    job_id,
                    user_id,
                    {
                        "status": "failed",
                        "error_message": err_msg,
                        "completed_at": datetime.now(timezone.utc).isoformat(),
                    },
                )
                await db.update_classification_run(
                    run_id,
                    user_id,
                    {
                        "status": "failed",
                        "error_message": err_msg,
                        "completed_at": datetime.now(timezone.utc).isoformat(),
                    },
                )
            except SupabaseDbError:
                pass


@router.patch(
    "/profile",
    response_model=ProfileOut,
    dependencies=[Depends(verify_origin)],
)
async def update_profile(
    payload: ProfileUpdateRequest,
    request: Request,
    user: Annotated[UserOut, Depends(get_current_user)],
    db: Annotated[SupabaseDbClient, Depends(get_db_client)],
    auth: Annotated[SupabaseAuthClient, Depends(get_auth_client)],
) -> ProfileOut:
    try:
        await db.ensure_profile(
            user_id=user.id, email=user.email, full_name=user.name
        )
        updated = await db.update_profile_name(user.id, payload.full_name)
    except SupabaseDbError as exc:
        raise _raise_db_error(exc) from exc

    access_token = request.cookies.get(ACCESS_COOKIE_NAME)
    if access_token:
        try:
            await auth.update_user_full_name(access_token, payload.full_name)
        except SupabaseAuthError:
            pass

    return ProfileOut(
        user_id=str(updated["user_id"]),
        full_name=str(updated["full_name"]),
        email=str(updated["email"]),
        default_ru_budget=float(updated.get("default_ru_budget") or 10.0),
    )


@router.get("/workspace/summary", response_model=WorkspaceSummaryOut)
async def workspace_summary(
    user: Annotated[UserOut, Depends(get_current_user)],
    db: Annotated[SupabaseDbClient, Depends(get_db_client)],
    ml: Annotated[HbbModelService, Depends(get_ml_engine)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> WorkspaceSummaryOut:
    try:
        ru_row = await db.get_ru_summary(
            user_id=user.id, email=user.email, full_name=user.name
        )
        creds_row = await db.get_quantum_credentials(user.id)
    except SupabaseDbError as exc:
        raise _raise_db_error(exc) from exc

    meta = await asyncio.to_thread(ml.get_metadata)
    return WorkspaceSummaryOut(
        ru_summary=_to_ru_summary(ru_row),
        credentials=_to_credentials_status(creds_row),
        model_meta=ModelMetaOut(**meta),
        encryption_configured=settings.encryption_configured,
    )


@router.get("/quantum-credentials", response_model=QuantumCredentialsStatusOut)
async def get_credentials(
    user: Annotated[UserOut, Depends(get_current_user)],
    db: Annotated[SupabaseDbClient, Depends(get_db_client)],
) -> QuantumCredentialsStatusOut:
    try:
        row = await db.get_quantum_credentials(user.id)
    except SupabaseDbError as exc:
        raise _raise_db_error(exc) from exc
    return _to_credentials_status(row)


@router.put(
    "/quantum-credentials",
    response_model=QuantumCredentialsStatusOut,
    dependencies=[Depends(verify_origin)],
)
async def upsert_credentials(
    payload: QuantumCredentialsUpsertRequest,
    user: Annotated[UserOut, Depends(get_current_user)],
    db: Annotated[SupabaseDbClient, Depends(get_db_client)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> QuantumCredentialsStatusOut:
    if not settings.encryption_configured:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "encryption_not_configured",
                "message": "CREDENTIALS_ENCRYPTION_KEY is missing in backend/.env.",
            },
        )

    try:
        existing = await db.get_quantum_credentials(user.id)
    except SupabaseDbError as exc:
        raise _raise_db_error(exc) from exc

    new_api_key = (payload.api_key or "").strip()
    new_crn = (payload.instance_crn or "").strip()

    if not existing and (not new_api_key or not new_crn):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "credentials_required",
                "message": "Both IBM Quantum API key and instance CRN are required.",
            },
        )

    try:
        encrypted_api_key = (
            encrypt_secret(new_api_key, settings.credentials_encryption_key)
            if new_api_key
            else existing["encrypted_api_key"]
        )
        encrypted_crn = (
            encrypt_secret(new_crn, settings.credentials_encryption_key)
            if new_crn
            else existing["encrypted_instance_crn"]
        )
        key_hint = (
            mask_secret_hint(new_api_key)
            if new_api_key
            else existing["key_hint"]
        )
    except CryptoError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={"code": "encryption_failed", "message": str(exc)},
        ) from exc

    record: dict[str, Any] = {
        "user_id": user.id,
        "provider": "ibm_quantum_platform",
        "encrypted_api_key": encrypted_api_key,
        "encrypted_instance_crn": encrypted_crn,
        "key_hint": key_hint,
        "preferred_backend": payload.preferred_backend,
        "max_ru_cap": round(payload.max_ru_cap, 4),
        "is_active": True,
    }
    if new_api_key or new_crn:
        record["last_verified_at"] = None

    try:
        saved = await db.upsert_quantum_credentials(record)
    except SupabaseDbError as exc:
        raise _raise_db_error(exc) from exc

    return _to_credentials_status(saved)


@router.post(
    "/quantum-credentials/verify",
    response_model=QuantumConnectionCheckOut,
    dependencies=[Depends(verify_origin)],
)
async def verify_credentials(
    user: Annotated[UserOut, Depends(get_current_user)],
    db: Annotated[SupabaseDbClient, Depends(get_db_client)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> QuantumConnectionCheckOut:
    try:
        row = await db.get_quantum_credentials(user.id)
    except SupabaseDbError as exc:
        raise _raise_db_error(exc) from exc

    if not row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "quantum_credentials_missing",
                "message": "Save your IBM Quantum API key and CRN before verifying.",
            },
        )

    api_key, instance_crn = _decrypt_user_credentials(row, settings)
    backend_name = str(row.get("preferred_backend") or "ibm_fez")
    try:
        info = await asyncio.to_thread(
            verify_ibm_backend, api_key, instance_crn, backend_name
        )
    except QuantumHardwareError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={"code": "ibm_connection_failed", "message": str(exc)},
        ) from exc

    try:
        await db.update_quantum_credentials(
            user.id,
            {"last_verified_at": datetime.now(timezone.utc).isoformat()},
        )
    except SupabaseDbError:
        pass

    return QuantumConnectionCheckOut(**info)


@router.delete(
    "/quantum-credentials",
    response_model=MessageResponse,
    dependencies=[Depends(verify_origin)],
)
async def delete_credentials(
    user: Annotated[UserOut, Depends(get_current_user)],
    db: Annotated[SupabaseDbClient, Depends(get_db_client)],
) -> MessageResponse:
    try:
        await db.delete_quantum_credentials(user.id)
    except SupabaseDbError as exc:
        raise _raise_db_error(exc) from exc
    return MessageResponse(message="Saved quantum credentials removed.")


@router.get("/samples", response_model=list[HbbSampleOut])
async def list_samples(
    _user: Annotated[UserOut, Depends(get_current_user)],
    db: Annotated[SupabaseDbClient, Depends(get_db_client)],
    all_three_only: Annotated[bool, Query()] = True,
    label: Annotated[str | None, Query()] = None,
) -> list[HbbSampleOut]:
    try:
        rows = await db.list_hbb_samples(
            all_three_only=all_three_only,
            label=label if label in ("Pathogenic", "Benign") else None,
        )
    except SupabaseDbError as exc:
        raise _raise_db_error(exc) from exc
    return [HbbSampleOut(**row) for row in rows]


@router.post(
    "/classify",
    response_model=ClassifyResponse,
    dependencies=[Depends(verify_origin)],
)
async def classify_variant(
    payload: ClassifyRequest,
    background_tasks: BackgroundTasks,
    user: Annotated[UserOut, Depends(get_current_user)],
    db: Annotated[SupabaseDbClient, Depends(get_db_client)],
    ml: Annotated[HbbModelService, Depends(get_ml_engine)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> ClassifyResponse:
    expected_label: str | None = None
    if payload.sample_id is not None:
        try:
            sample = await db.get_hbb_sample_by_id(payload.sample_id)
        except SupabaseDbError as exc:
            raise _raise_db_error(exc) from exc
        if sample:
            expected_label = str(sample["ground_truth_label"])

    input_features: dict[str, Any] = {
        "variation_name": payload.variation_name or "Custom HBB variant",
        "variant_type": payload.variant_type,
        "start_grch38": payload.start_grch38,
        "variant_length": payload.variant_length,
        "molecular_consequence": payload.molecular_consequence,
    }

    now_iso = datetime.now(timezone.utc).isoformat()

    if payload.mode == "classical":
        result = await asyncio.to_thread(
            ml.predict_classical, input_features, payload.classical_model
        )
        predicted = result["predicted_label"]
        is_correct = (predicted == expected_label) if expected_label else None
        try:
            await db.ensure_profile(user.id, user.email, user.name)
            run_row = await db.create_classification_run(
                {
                    "user_id": user.id,
                    "sample_id": payload.sample_id,
                    "mode": "classical",
                    "model_name": result["model_name"],
                    "input_features": input_features,
                    "predicted_label": predicted,
                    "confidence": result["confidence"],
                    "expected_label": expected_label,
                    "is_correct": is_correct,
                    "status": "completed",
                    "latency_ms": result["latency_ms"],
                    "details": {
                        **result["details"],
                        "probability_pathogenic": result["probability_pathogenic"],
                    },
                    "completed_at": now_iso,
                }
            )
        except SupabaseDbError as exc:
            raise _raise_db_error(exc) from exc
        return ClassifyResponse(run=ClassificationRunOut(**run_row))

    if payload.mode == "quantum_sim":
        result = await asyncio.to_thread(ml.predict_quantum_sim, input_features)
        predicted = result["predicted_label"]
        is_correct = (predicted == expected_label) if expected_label else None
        try:
            await db.ensure_profile(user.id, user.email, user.name)
            run_row = await db.create_classification_run(
                {
                    "user_id": user.id,
                    "sample_id": payload.sample_id,
                    "mode": "quantum_sim",
                    "model_name": result["model_name"],
                    "input_features": input_features,
                    "predicted_label": predicted,
                    "confidence": result["confidence"],
                    "expected_label": expected_label,
                    "is_correct": is_correct,
                    "status": "completed",
                    "latency_ms": result["latency_ms"],
                    "details": {
                        **result["details"],
                        "probability_pathogenic": result["probability_pathogenic"],
                    },
                    "completed_at": now_iso,
                }
            )
        except SupabaseDbError as exc:
            raise _raise_db_error(exc) from exc
        return ClassifyResponse(run=ClassificationRunOut(**run_row))

    # Mode: quantum_hardware (budget-gated real IBM Quantum Runtime submission)
    if not settings.encryption_configured:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "encryption_not_configured",
                "message": "CREDENTIALS_ENCRYPTION_KEY is missing in backend/.env.",
            },
        )

    try:
        creds_row = await db.get_quantum_credentials(user.id)
        ru_row = await db.get_ru_summary(user.id, user.email, user.name)
    except SupabaseDbError as exc:
        raise _raise_db_error(exc) from exc

    if not creds_row or not creds_row.get("is_active", True):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "quantum_credentials_missing",
                "message": (
                    "Configure your IBM Quantum API key and instance CRN "
                    "in Quantum Settings before submitting a hardware job."
                ),
            },
        )

    api_key, instance_crn = _decrypt_user_credentials(creds_row, settings)
    backend_name = (
        payload.backend_name
        or str(creds_row.get("preferred_backend") or "ibm_fez")
    ).strip()
    max_ru_cap = float(creds_row.get("max_ru_cap") or 1.0)

    circuits, prep_meta = await asyncio.to_thread(
        ml.prepare_hardware_circuits, input_features, payload.shots
    )
    ru_estimated = float(prep_meta["ru_estimated"])
    ru_summary_before = _to_ru_summary(ru_row)

    if ru_estimated > max_ru_cap:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "ru_cap_exceeded",
                "message": (
                    f"Estimated cost ({ru_estimated:.4f} RU) exceeds your per-job cap "
                    f"({max_ru_cap:.4f} RU). Increase your cap in Quantum Settings or lower shots."
                ),
            },
        )

    if ru_summary_before.ru_remaining < ru_estimated:
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail={
                "code": "insufficient_ru_budget",
                "message": (
                    f"Insufficient RU credits remaining ({ru_summary_before.ru_remaining:.4f} RU "
                    f"available, {ru_estimated:.4f} RU estimated for this job)."
                ),
            },
        )

    try:
        run_row = await db.create_classification_run(
            {
                "user_id": user.id,
                "sample_id": payload.sample_id,
                "mode": "quantum_hardware",
                "model_name": "qsvc_6q_ibm_hardware",
                "input_features": input_features,
                "expected_label": expected_label,
                "status": "queued",
                "ibm_backend": backend_name,
                "ibm_job_ids": [],
                "shots": payload.shots,
                "details": prep_meta,
            }
        )
        job_row = await db.create_quantum_job(
            {
                "user_id": user.id,
                "run_id": run_row["id"],
                "sample_id": payload.sample_id,
                "provider": "ibm_quantum_platform",
                "backend_name": backend_name,
                "job_type": "qsvc_kernel_inference",
                "n_qubits": int(prep_meta["n_qubits"]),
                "n_circuits": int(prep_meta["n_circuits"]),
                "shots": payload.shots,
                "status": "queued",
                "ru_estimated": ru_estimated,
                "ru_source": "estimated",
                "input_features": input_features,
                "computed_result": {
                    "ideal_reference": prep_meta["ideal_reference"],
                    "classical_reference": prep_meta["classical_reference"],
                },
            }
        )
        ru_after_row = await db.get_ru_summary(user.id, user.email, user.name)
    except SupabaseDbError as exc:
        raise _raise_db_error(exc) from exc

    background_tasks.add_task(
        _submit_ibm_job_background,
        settings=settings,
        user_id=user.id,
        run_id=int(run_row["id"]),
        job_id=int(job_row["id"]),
        api_key=api_key,
        instance_crn=instance_crn,
        backend_name=backend_name,
        circuits=circuits,
        shots=payload.shots,
        n_qubits=int(prep_meta["n_qubits"]),
    )

    return ClassifyResponse(
        run=ClassificationRunOut(**run_row),
        quantum_job=QuantumJobOut(**job_row),
        ru_summary=_to_ru_summary(ru_after_row),
    )


@router.get("/classification-runs", response_model=list[ClassificationRunOut])
async def list_runs(
    user: Annotated[UserOut, Depends(get_current_user)],
    db: Annotated[SupabaseDbClient, Depends(get_db_client)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[ClassificationRunOut]:
    try:
        rows = await db.list_classification_runs(user.id, limit=limit)
    except SupabaseDbError as exc:
        raise _raise_db_error(exc) from exc
    return [ClassificationRunOut(**row) for row in rows]


@router.get("/quantum-jobs", response_model=QuantumJobsHistoryOut)
async def list_quantum_jobs(
    user: Annotated[UserOut, Depends(get_current_user)],
    db: Annotated[SupabaseDbClient, Depends(get_db_client)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> QuantumJobsHistoryOut:
    try:
        ru_row = await db.get_ru_summary(user.id, user.email, user.name)
        jobs = await db.list_quantum_jobs(user.id, limit=limit)
    except SupabaseDbError as exc:
        raise _raise_db_error(exc) from exc
    return QuantumJobsHistoryOut(
        ru_summary=_to_ru_summary(ru_row),
        jobs=[QuantumJobOut(**row) for row in jobs],
    )


@router.post(
    "/quantum-jobs/{job_id}/refresh",
    response_model=QuantumJobOut,
    dependencies=[Depends(verify_origin)],
)
async def refresh_quantum_job(
    job_id: int,
    user: Annotated[UserOut, Depends(get_current_user)],
    db: Annotated[SupabaseDbClient, Depends(get_db_client)],
    ml: Annotated[HbbModelService, Depends(get_ml_engine)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> QuantumJobOut:
    try:
        job_row = await db.get_quantum_job(job_id, user.id)
    except SupabaseDbError as exc:
        raise _raise_db_error(exc) from exc

    if not job_row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "job_not_found", "message": "Quantum job not found."},
        )

    if job_row["status"] in ("completed", "failed", "cancelled"):
        return QuantumJobOut(**job_row)

    ibm_job_id = job_row.get("ibm_job_id")
    if not ibm_job_id:
        return QuantumJobOut(**job_row)

    try:
        creds_row = await db.get_quantum_credentials(user.id)
    except SupabaseDbError as exc:
        raise _raise_db_error(exc) from exc

    if not creds_row:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "quantum_credentials_missing",
                "message": "IBM Quantum credentials are missing for this account.",
            },
        )

    api_key, instance_crn = _decrypt_user_credentials(creds_row, settings)
    try:
        poll = await asyncio.to_thread(
            poll_qsvc_job,
            api_key,
            instance_crn,
            str(ibm_job_id),
            int(job_row.get("n_qubits") or 6),
        )
    except QuantumHardwareError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={"code": "ibm_poll_failed", "message": str(exc)},
        ) from exc

    now_iso = datetime.now(timezone.utc).isoformat()
    next_status = poll["status"]
    job_patch: dict[str, Any] = {"status": next_status}
    run_patch: dict[str, Any] = {"status": next_status}

    if next_status in ("completed", "failed", "cancelled"):
        job_patch["completed_at"] = now_iso
        run_patch["completed_at"] = now_iso
        if poll.get("ru_used") is not None:
            job_patch["ru_used"] = float(poll["ru_used"])
            job_patch["ru_source"] = "ibm_posted"
            run_patch["ru_used"] = float(poll["ru_used"])
        if poll.get("error_message"):
            job_patch["error_message"] = str(poll["error_message"])[:500]
            run_patch["error_message"] = str(poll["error_message"])[:500]

    if next_status == "completed" and "kernel_vector" in poll:
        scored = await asyncio.to_thread(
            ml.score_hardware_kernel, poll["kernel_vector"]
        )
        existing_computed = dict(job_row.get("computed_result") or {})
        job_patch["computed_result"] = {
            **existing_computed,
            **scored,
            "ibm_metrics": poll.get("ibm_metrics") or {},
        }
        run_patch["predicted_label"] = scored["predicted_label"]
        run_patch["confidence"] = scored["confidence"]
        run_patch["details"] = {
            **existing_computed,
            **scored,
        }
        if job_row.get("sample_id") is not None:
            try:
                sample = await db.get_hbb_sample_by_id(int(job_row["sample_id"]))
                if sample:
                    run_patch["is_correct"] = (
                        scored["predicted_label"] == sample["ground_truth_label"]
                    )
            except SupabaseDbError:
                pass

    try:
        updated_job = await db.update_quantum_job(job_id, user.id, job_patch)
        if job_row.get("run_id") is not None:
            await db.update_classification_run(
                int(job_row["run_id"]), user.id, run_patch
            )
    except SupabaseDbError as exc:
        raise _raise_db_error(exc) from exc

    return QuantumJobOut(**(updated_job or job_row))
