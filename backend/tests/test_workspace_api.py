import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.config import Settings, get_settings  # noqa: E402
from app.dependencies import get_current_user, get_db_client, get_ml_engine  # noqa: E402
from app.main import create_app  # noqa: E402
from app.routers.auth import get_http_client  # noqa: E402
from app.schemas.auth import UserOut  # noqa: E402
from app.services.crypto import (  # noqa: E402
    CryptoError,
    decrypt_secret,
    encrypt_secret,
    mask_secret_hint,
)
from app.services.ml_engine import HbbModelService  # noqa: E402

TEST_USER = UserOut(
    id="user-abc",
    email="ada@example.com",
    name="Ada Lovelace",
    email_verified=True,
)


class _FakeDb:
    def __init__(self, initial_budget: float = 10.0) -> None:
        self.profile = {
            "user_id": TEST_USER.id,
            "full_name": TEST_USER.name,
            "email": TEST_USER.email,
            "default_ru_budget": initial_budget,
        }
        self.creds = None
        self.runs = []
        self.jobs = []
        self.samples = [
            {
                "id": 1,
                "clinvar_id": 15494,
                "variation_name": "NM_000518.4(HBB):c.277C>A (p.His93Asn)",
                "variant_type": "single nucleotide variant",
                "chromosome": "11",
                "start_grch38": 5226615,
                "stop_grch38": 5226615,
                "variant_length": 1,
                "molecular_consequence": "missense variant",
                "traits": "Hemoglobinopathy",
                "review_status": "no assertion criteria provided",
                "ground_truth_label": "Pathogenic",
                "test_index": 243,
                "classical_prediction": "Pathogenic",
                "quantum_sim_prediction": "Pathogenic",
                "quantum_hw_prediction": "Pathogenic",
                "classical_correct": True,
                "quantum_sim_correct": True,
                "quantum_hw_correct": True,
                "all_three_correct": True,
                "is_featured": True,
            }
        ]
        self._next_run_id = 1
        self._next_job_id = 1

    async def ensure_profile(self, user_id, email, full_name):
        return self.profile

    async def update_profile_name(self, user_id, full_name):
        self.profile["full_name"] = full_name
        return self.profile

    async def get_ru_summary(self, user_id, email, full_name):
        spent = sum(
            (j["ru_used"] if j["ru_used"] is not None else (j["ru_estimated"] if j["status"] == "completed" else 0.0))
            for j in self.jobs
            if j["status"] in ("completed", "failed", "cancelled")
        )
        reserved = sum(
            (j["ru_used"] if j["ru_used"] is not None else j["ru_estimated"])
            for j in self.jobs
            if j["status"] in ("queued", "running")
        )
        budget = float(self.profile["default_ru_budget"])
        return {
            "user_id": user_id,
            "ru_budget": budget,
            "ru_spent": round(spent, 6),
            "ru_reserved": round(reserved, 6),
            "ru_remaining": round(budget - spent - reserved, 6),
            "total_jobs": len(self.jobs),
            "completed_jobs": sum(1 for j in self.jobs if j["status"] == "completed"),
            "active_jobs": sum(1 for j in self.jobs if j["status"] in ("queued", "running")),
            "failed_jobs": sum(1 for j in self.jobs if j["status"] == "failed"),
        }

    async def get_quantum_credentials(self, user_id):
        return self.creds

    async def upsert_quantum_credentials(self, record):
        self.creds = {
            **record,
            "last_verified_at": record.get("last_verified_at"),
            "updated_at": "2026-12-26T15:00:00Z",
        }
        return self.creds

    async def update_quantum_credentials(self, user_id, patch_data):
        if self.creds:
            self.creds.update(patch_data)
        return self.creds

    async def delete_quantum_credentials(self, user_id):
        self.creds = None

    async def list_hbb_samples(self, *, all_three_only=True, label=None):
        return self.samples

    async def get_hbb_sample_by_id(self, sample_id):
        return next((s for s in self.samples if s["id"] == sample_id), None)

    async def create_classification_run(self, record):
        row = {
            "id": self._next_run_id,
            "created_at": "2026-12-26T15:00:00Z",
            "updated_at": "2026-12-26T15:00:00Z",
            "completed_at": None,
            "ibm_job_ids": [],
            "details": {},
            **record,
        }
        self._next_run_id += 1
        self.runs.insert(0, row)
        return row

    async def update_classification_run(self, run_id, user_id, patch_data):
        for row in self.runs:
            if row["id"] == run_id and row["user_id"] == user_id:
                row.update(patch_data)
                return row
        return None

    async def list_classification_runs(self, user_id, limit=50):
        return self.runs[:limit]

    async def create_quantum_job(self, record):
        row = {
            "id": self._next_job_id,
            "submitted_at": "2026-12-26T15:00:00Z",
            "completed_at": None,
            "updated_at": "2026-12-26T15:00:00Z",
            "ru_used": None,
            "ibm_job_id": None,
            "error_message": None,
            **record,
        }
        self._next_job_id += 1
        self.jobs.insert(0, row)
        return row

    async def update_quantum_job(self, job_id, user_id, patch_data):
        for row in self.jobs:
            if row["id"] == job_id and row["user_id"] == user_id:
                row.update(patch_data)
                return row
        return None

    async def get_quantum_job(self, job_id, user_id):
        return next(
            (j for j in self.jobs if j["id"] == job_id and j["user_id"] == user_id),
            None,
        )

    async def list_quantum_jobs(self, user_id, limit=50):
        return self.jobs[:limit]


class CryptoTests(unittest.TestCase):
    def test_roundtrip_standard_and_derived_keys(self):
        fernet_key = Fernet.generate_key().decode("utf-8")
        ct = encrypt_secret("my-ibm-token-1234", fernet_key)
        self.assertNotIn("my-ibm-token-1234", ct)
        self.assertEqual(decrypt_secret(ct, fernet_key), "my-ibm-token-1234")

        non_fernet_44 = "A" * 43 + "="
        ct2 = encrypt_secret("my-crn-value-5678", non_fernet_44)
        self.assertEqual(decrypt_secret(ct2, non_fernet_44), "my-crn-value-5678")
        self.assertEqual(mask_secret_hint("my-ibm-token-1234"), "••••1234")

        with self.assertRaises(CryptoError):
            decrypt_secret(ct, "B" * 44)


class WorkspaceApiTests(unittest.TestCase):
    shared_ml = HbbModelService()

    def _build_client(self, db: _FakeDb, *, authenticated: bool = True):
        app = create_app()
        settings = Settings(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="sb_secret_test",
            credentials_encryption_key=Fernet.generate_key().decode("utf-8"),
            frontend_url="http://localhost:5173",
        )
        app.dependency_overrides[get_settings] = lambda: settings
        app.dependency_overrides[get_db_client] = lambda: db
        app.dependency_overrides[get_ml_engine] = lambda: self.shared_ml
        app.dependency_overrides[get_http_client] = lambda: httpx.AsyncClient(
            transport=httpx.MockTransport(lambda req: httpx.Response(200, json=[]))
        )
        if authenticated:
            app.dependency_overrides[get_current_user] = lambda: TEST_USER
        return TestClient(app), settings

    def test_requires_auth(self):
        client, _ = self._build_client(_FakeDb(), authenticated=False)
        for path in (
            "/api/workspace/summary",
            "/api/samples",
            "/api/quantum-credentials",
            "/api/quantum-jobs",
        ):
            self.assertEqual(client.get(path).status_code, 401)
        self.assertEqual(
            client.patch("/api/profile", json={"full_name": "New Name"}).status_code,
            401,
        )

    def test_update_profile_name(self):
        db = _FakeDb()
        client, _ = self._build_client(db)
        res = client.patch("/api/profile", json={"full_name": "  Ada Byron  "})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["full_name"], "Ada Byron")
        self.assertEqual(db.profile["full_name"], "Ada Byron")

    def test_credentials_are_encrypted_and_never_returned(self):
        db = _FakeDb()
        client, _ = self._build_client(db)
        res = client.put(
            "/api/quantum-credentials",
            json={
                "api_key": "ibm-secret-token-9876",
                "instance_crn": "crn:v1:bluemix:public:quantum:test-1234",
                "preferred_backend": "ibm_fez",
                "max_ru_cap": 0.5,
            },
        )
        self.assertEqual(res.status_code, 200)
        self.assertNotIn("ibm-secret-token-9876", res.text)
        self.assertNotIn("crn:v1:bluemix", res.text)
        self.assertEqual(res.json()["key_hint"], "••••9876")
        self.assertNotIn("ibm-secret-token-9876", db.creds["encrypted_api_key"])
        self.assertNotIn("crn:v1:bluemix", db.creds["encrypted_instance_crn"])

    def test_classical_and_quantum_sim_classify(self):
        db = _FakeDb()
        client, _ = self._build_client(db)

        for model in ("logistic_regression", "random_forest", "rbf_svm_6pca"):
            res = client.post(
                "/api/classify",
                json={
                    "mode": "classical",
                    "classical_model": model,
                    "sample_id": 1,
                    "variant_type": "single nucleotide variant",
                    "start_grch38": 5226615,
                    "variant_length": 1,
                    "molecular_consequence": "missense variant",
                },
            )
            self.assertEqual(res.status_code, 200)
            self.assertIn(res.json()["run"]["predicted_label"], ("Pathogenic", "Benign"))

        res_q = client.post(
            "/api/classify",
            json={
                "mode": "quantum_sim",
                "sample_id": 1,
                "variant_type": "single nucleotide variant",
                "start_grch38": 5226615,
                "variant_length": 1,
                "molecular_consequence": "missense variant",
            },
        )
        self.assertEqual(res_q.status_code, 200)
        self.assertEqual(res_q.json()["run"]["mode"], "quantum_sim")
        self.assertEqual(len(res_q.json()["run"]["details"]["kernel_preview"]), 24)
        self.assertEqual(len(db.runs), 4)

    def test_hardware_job_budget_and_ru_accounting(self):
        db = _FakeDb(initial_budget=10.0)
        client, _ = self._build_client(db)

        # Missing credentials -> 400
        res_missing = client.post(
            "/api/classify",
            json={
                "mode": "quantum_hardware",
                "sample_id": 1,
                "variant_type": "single nucleotide variant",
                "start_grch38": 5226615,
                "variant_length": 1,
                "molecular_consequence": "missense variant",
                "shots": 64,
            },
        )
        self.assertEqual(res_missing.status_code, 400)

        # Save credentials
        client.put(
            "/api/quantum-credentials",
            json={
                "api_key": "ibm-secret-token-1111",
                "instance_crn": "crn:v1:test",
                "preferred_backend": "ibm_fez",
                "max_ru_cap": 1.0,
            },
        )

        # Mock IBM submission inside background task so no network call occurs
        real_async_client = httpx.AsyncClient
        with patch(
            "app.routers.workspace.submit_qsvc_job",
            return_value={
                "ibm_job_id": "ibm-job-001",
                "backend_name": "ibm_fez",
                "ibm_status": "QUEUED",
            },
        ), patch(
            "app.routers.workspace.httpx.AsyncClient",
            side_effect=lambda *args, **kwargs: real_async_client(
                transport=httpx.MockTransport(lambda req: httpx.Response(200, json=[]))
            ),
        ):
            res_hw = client.post(
                "/api/classify",
                json={
                    "mode": "quantum_hardware",
                    "sample_id": 1,
                    "variant_type": "single nucleotide variant",
                    "start_grch38": 5226615,
                    "variant_length": 1,
                    "molecular_consequence": "missense variant",
                    "shots": 64,
                },
            )
        self.assertEqual(res_hw.status_code, 200)
        body = res_hw.json()
        self.assertIsNotNone(body["quantum_job"])
        self.assertLess(body["ru_summary"]["ru_remaining"], 10.0)
        self.assertGreater(body["ru_summary"]["ru_reserved"], 0.0)

        # Insufficient budget check -> 402
        db.profile["default_ru_budget"] = 0.05
        res_402 = client.post(
            "/api/classify",
            json={
                "mode": "quantum_hardware",
                "sample_id": 1,
                "variant_type": "single nucleotide variant",
                "start_grch38": 5226615,
                "variant_length": 1,
                "molecular_consequence": "missense variant",
                "shots": 64,
            },
        )
        self.assertEqual(res_402.status_code, 402)


if __name__ == "__main__":
    unittest.main()
