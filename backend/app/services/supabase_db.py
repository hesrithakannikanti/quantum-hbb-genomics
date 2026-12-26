from typing import Any

import httpx
from fastapi import status

from app.config import Settings


class SupabaseDbError(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


def _map_postgrest_error(response: httpx.Response) -> SupabaseDbError:
    try:
        payload = response.json()
    except ValueError:
        payload = {}

    pg_code = str(payload.get("code") or "")
    pg_msg = str(payload.get("message") or payload.get("details") or "")

    if pg_code in ("PGRST205", "42P01") or "could not find the table" in pg_msg.lower():
        return SupabaseDbError(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "schema_missing",
            "Required Supabase tables are missing. Run backend/sql/001_schema.sql, "
            "002_seed_hbb_samples.sql, and 003_quantum_jobs_and_ru_budget.sql in SQL Editor.",
        )
    if pg_code == "42501" or "permission denied" in pg_msg.lower():
        return SupabaseDbError(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "db_permission_denied",
            f"{pg_msg or 'Permission denied.'} Run backend/sql/004_grant_service_role.sql "
            "in Supabase SQL Editor to grant access to the backend service_role.",
        )
    if pg_code == "42703":
        return SupabaseDbError(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "schema_outdated",
            "Database schema is outdated. Run backend/sql/003_quantum_jobs_and_ru_budget.sql "
            "in Supabase SQL Editor.",
        )
    if pg_code == "23505":
        return SupabaseDbError(
            status.HTTP_409_CONFLICT,
            "duplicate_record",
            "A record with this identifier already exists.",
        )
    if 400 <= response.status_code < 500:
        return SupabaseDbError(
            response.status_code,
            pg_code or "db_request_error",
            pg_msg or "Database request failed.",
        )
    return SupabaseDbError(
        status.HTTP_502_BAD_GATEWAY,
        "db_unavailable",
        "Database service is temporarily unavailable.",
    )


class SupabaseDbClient:
    """Backend-only PostgREST client using the server service_role/secret key."""

    def __init__(self, http_client: httpx.AsyncClient, settings: Settings) -> None:
        self._http = http_client
        self._settings = settings

    def _ensure_configured(self) -> tuple[str, str]:
        if not self._settings.supabase_configured:
            raise SupabaseDbError(
                status.HTTP_503_SERVICE_UNAVAILABLE,
                "db_not_configured",
                "Supabase backend credentials are not configured.",
            )
        return (
            self._settings.normalized_supabase_url,
            self._settings.supabase_service_role_key.strip(),
        )

    def _headers(
        self, api_key: str, *, prefer: str | None = None
    ) -> dict[str, str]:
        headers = {
            "apikey": api_key,
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        if prefer:
            headers["Prefer"] = prefer
        return headers

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, str] | None = None,
        json_body: Any = None,
        prefer: str | None = None,
    ) -> Any:
        base_url, api_key = self._ensure_configured()
        url = f"{base_url}/rest/v1/{path.lstrip('/')}"
        try:
            response = await self._http.request(
                method,
                url,
                headers=self._headers(api_key, prefer=prefer),
                params=params,
                json=json_body,
            )
        except httpx.RequestError as exc:
            raise SupabaseDbError(
                status.HTTP_502_BAD_GATEWAY,
                "db_unreachable",
                "Could not reach the Supabase database.",
            ) from exc

        if response.status_code >= 400:
            raise _map_postgrest_error(response)

        if not response.content:
            return None
        try:
            return response.json()
        except ValueError:
            return None

    async def ensure_profile(
        self, user_id: str, email: str, full_name: str
    ) -> dict[str, Any]:
        await self._request(
            "POST",
            "profiles",
            params={"on_conflict": "user_id"},
            json_body={
                "user_id": user_id,
                "email": email,
                "full_name": full_name,
            },
            prefer="resolution=ignore-duplicates,return=minimal",
        )
        rows = await self._request(
            "GET",
            "profiles",
            params={
                "user_id": f"eq.{user_id}",
                "select": "user_id,full_name,email,default_ru_budget,created_at,updated_at",
                "limit": "1",
            },
        )
        if not rows:
            raise SupabaseDbError(
                status.HTTP_404_NOT_FOUND,
                "profile_not_found",
                "User profile could not be initialized.",
            )
        return rows[0]

    async def update_profile_name(
        self, user_id: str, full_name: str
    ) -> dict[str, Any]:
        rows = await self._request(
            "PATCH",
            "profiles",
            params={"user_id": f"eq.{user_id}"},
            json_body={"full_name": full_name},
            prefer="return=representation",
        )
        if not rows:
            raise SupabaseDbError(
                status.HTTP_404_NOT_FOUND,
                "profile_not_found",
                "User profile was not found.",
            )
        return rows[0]

    async def get_ru_summary(
        self, user_id: str, email: str, full_name: str
    ) -> dict[str, Any]:
        await self.ensure_profile(user_id=user_id, email=email, full_name=full_name)
        rows = await self._request(
            "GET",
            "user_quantum_ru_summary",
            params={
                "user_id": f"eq.{user_id}",
                "select": (
                    "user_id,ru_budget,ru_spent,ru_reserved,ru_remaining,"
                    "total_jobs,completed_jobs,active_jobs,failed_jobs"
                ),
                "limit": "1",
            },
        )
        if rows:
            return rows[0]
        return {
            "user_id": user_id,
            "ru_budget": self._settings.default_ru_budget,
            "ru_spent": 0.0,
            "ru_reserved": 0.0,
            "ru_remaining": self._settings.default_ru_budget,
            "total_jobs": 0,
            "completed_jobs": 0,
            "active_jobs": 0,
            "failed_jobs": 0,
        }

    async def get_quantum_credentials(self, user_id: str) -> dict[str, Any] | None:
        rows = await self._request(
            "GET",
            "user_quantum_credentials",
            params={
                "user_id": f"eq.{user_id}",
                "select": (
                    "user_id,provider,encrypted_api_key,encrypted_instance_crn,"
                    "key_hint,preferred_backend,max_ru_cap,is_active,"
                    "last_verified_at,created_at,updated_at"
                ),
                "limit": "1",
            },
        )
        return rows[0] if rows else None

    async def upsert_quantum_credentials(
        self, record: dict[str, Any]
    ) -> dict[str, Any]:
        rows = await self._request(
            "POST",
            "user_quantum_credentials",
            params={"on_conflict": "user_id"},
            json_body=record,
            prefer="resolution=merge-duplicates,return=representation",
        )
        return rows[0]

    async def update_quantum_credentials(
        self, user_id: str, patch: dict[str, Any]
    ) -> dict[str, Any] | None:
        rows = await self._request(
            "PATCH",
            "user_quantum_credentials",
            params={"user_id": f"eq.{user_id}"},
            json_body=patch,
            prefer="return=representation",
        )
        return rows[0] if rows else None

    async def delete_quantum_credentials(self, user_id: str) -> None:
        await self._request(
            "DELETE",
            "user_quantum_credentials",
            params={"user_id": f"eq.{user_id}"},
            prefer="return=minimal",
        )

    async def list_hbb_samples(
        self,
        *,
        all_three_only: bool = True,
        label: str | None = None,
    ) -> list[dict[str, Any]]:
        params: dict[str, str] = {
            "select": (
                "id,clinvar_id,variation_name,variant_type,chromosome,"
                "start_grch38,stop_grch38,variant_length,molecular_consequence,"
                "traits,review_status,ground_truth_label,test_index,"
                "classical_prediction,quantum_sim_prediction,quantum_hw_prediction,"
                "classical_correct,quantum_sim_correct,quantum_hw_correct,"
                "all_three_correct,is_featured"
            ),
            "order": "ground_truth_label.desc,clinvar_id.asc",
        }
        if all_three_only:
            params["all_three_correct"] = "eq.true"
        if label in ("Pathogenic", "Benign"):
            params["ground_truth_label"] = f"eq.{label}"
        rows = await self._request("GET", "hbb_samples", params=params)
        return list(rows or [])

    async def get_hbb_sample_by_id(self, sample_id: int) -> dict[str, Any] | None:
        rows = await self._request(
            "GET",
            "hbb_samples",
            params={
                "id": f"eq.{sample_id}",
                "select": (
                    "id,clinvar_id,variation_name,variant_type,chromosome,"
                    "start_grch38,stop_grch38,variant_length,molecular_consequence,"
                    "traits,review_status,ground_truth_label,test_index,"
                    "classical_prediction,quantum_sim_prediction,quantum_hw_prediction,"
                    "classical_correct,quantum_sim_correct,quantum_hw_correct,"
                    "all_three_correct,is_featured"
                ),
                "limit": "1",
            },
        )
        return rows[0] if rows else None

    async def create_classification_run(
        self, record: dict[str, Any]
    ) -> dict[str, Any]:
        rows = await self._request(
            "POST",
            "classification_runs",
            json_body=record,
            prefer="return=representation",
        )
        return rows[0]

    async def update_classification_run(
        self, run_id: int, user_id: str, patch: dict[str, Any]
    ) -> dict[str, Any] | None:
        rows = await self._request(
            "PATCH",
            "classification_runs",
            params={"id": f"eq.{run_id}", "user_id": f"eq.{user_id}"},
            json_body=patch,
            prefer="return=representation",
        )
        return rows[0] if rows else None

    async def list_classification_runs(
        self, user_id: str, limit: int = 50
    ) -> list[dict[str, Any]]:
        rows = await self._request(
            "GET",
            "classification_runs",
            params={
                "user_id": f"eq.{user_id}",
                "select": (
                    "id,user_id,sample_id,mode,model_name,input_features,"
                    "predicted_label,confidence,expected_label,is_correct,status,"
                    "ibm_backend,ibm_job_ids,shots,ru_used,latency_ms,details,"
                    "error_message,created_at,updated_at,completed_at"
                ),
                "order": "created_at.desc",
                "limit": str(max(1, min(limit, 200))),
            },
        )
        return list(rows or [])

    async def create_quantum_job(self, record: dict[str, Any]) -> dict[str, Any]:
        rows = await self._request(
            "POST",
            "quantum_jobs",
            json_body=record,
            prefer="return=representation",
        )
        return rows[0]

    async def update_quantum_job(
        self, job_id: int, user_id: str, patch: dict[str, Any]
    ) -> dict[str, Any] | None:
        rows = await self._request(
            "PATCH",
            "quantum_jobs",
            params={"id": f"eq.{job_id}", "user_id": f"eq.{user_id}"},
            json_body=patch,
            prefer="return=representation",
        )
        return rows[0] if rows else None

    async def get_quantum_job(
        self, job_id: int, user_id: str
    ) -> dict[str, Any] | None:
        rows = await self._request(
            "GET",
            "quantum_jobs",
            params={
                "id": f"eq.{job_id}",
                "user_id": f"eq.{user_id}",
                "select": (
                    "id,user_id,run_id,sample_id,provider,backend_name,ibm_job_id,"
                    "job_type,n_qubits,n_circuits,shots,status,ru_estimated,"
                    "ru_used,ru_source,input_features,computed_result,"
                    "error_message,submitted_at,completed_at,updated_at"
                ),
                "limit": "1",
            },
        )
        return rows[0] if rows else None

    async def list_quantum_jobs(
        self, user_id: str, limit: int = 50
    ) -> list[dict[str, Any]]:
        rows = await self._request(
            "GET",
            "quantum_jobs",
            params={
                "user_id": f"eq.{user_id}",
                "select": (
                    "id,user_id,run_id,sample_id,provider,backend_name,ibm_job_id,"
                    "job_type,n_qubits,n_circuits,shots,status,ru_estimated,"
                    "ru_used,ru_source,input_features,computed_result,"
                    "error_message,submitted_at,completed_at,updated_at"
                ),
                "order": "submitted_at.desc",
                "limit": str(max(1, min(limit, 200))),
            },
        )
        return list(rows or [])
