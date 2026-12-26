from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ProfileUpdateRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    full_name: str = Field(min_length=1, max_length=120)

    @field_validator("full_name")
    @classmethod
    def validate_full_name(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if not cleaned:
            raise ValueError("Please enter your full name.")
        if any(ord(ch) < 32 for ch in cleaned):
            raise ValueError("Name contains invalid characters.")
        return cleaned


class ProfileOut(BaseModel):
    user_id: str
    full_name: str
    email: str
    default_ru_budget: float


class QuantumCredentialsUpsertRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    api_key: str | None = Field(default=None, max_length=512)
    instance_crn: str | None = Field(default=None, max_length=512)
    preferred_backend: str = Field(default="ibm_fez", min_length=2, max_length=64)
    max_ru_cap: float = Field(default=1.0, gt=0.0, le=100.0)

    @field_validator("preferred_backend")
    @classmethod
    def clean_backend(cls, value: str) -> str:
        return value.strip()


class QuantumCredentialsStatusOut(BaseModel):
    configured: bool
    provider: str = "ibm_quantum_platform"
    key_hint: str | None = None
    preferred_backend: str = "ibm_fez"
    max_ru_cap: float = 1.0
    is_active: bool = False
    last_verified_at: datetime | None = None
    updated_at: datetime | None = None


class QuantumConnectionCheckOut(BaseModel):
    backend_name: str
    operational: bool
    ready: bool
    num_qubits: int
    pending_jobs: int
    max_experiments: int
    status_msg: str


class RuSummaryOut(BaseModel):
    ru_budget: float
    ru_spent: float
    ru_reserved: float
    ru_remaining: float
    total_jobs: int
    completed_jobs: int
    active_jobs: int
    failed_jobs: int


class ModelMetaOut(BaseModel):
    n_qubits: int
    n_support_vectors: int
    n_features: int
    variant_types: list[str]
    consequence_vocab: list[str]
    estimated_ru_64_shots: float
    estimated_ru_128_shots: float
    estimated_ru_256_shots: float
    classical_models: list[dict[str, str]]
    n_train: int
    n_test: int


class WorkspaceSummaryOut(BaseModel):
    ru_summary: RuSummaryOut
    credentials: QuantumCredentialsStatusOut
    model_meta: ModelMetaOut
    encryption_configured: bool


class HbbSampleOut(BaseModel):
    id: int
    clinvar_id: int
    variation_name: str
    variant_type: str
    chromosome: str
    start_grch38: int
    stop_grch38: int | None = None
    variant_length: int
    molecular_consequence: str
    traits: str | None = None
    review_status: str | None = None
    ground_truth_label: Literal["Pathogenic", "Benign"]
    test_index: int | None = None
    classical_prediction: str | None = None
    quantum_sim_prediction: str | None = None
    quantum_hw_prediction: str | None = None
    classical_correct: bool | None = None
    quantum_sim_correct: bool | None = None
    quantum_hw_correct: bool | None = None
    all_three_correct: bool = False


class ClassifyRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    mode: Literal["classical", "quantum_sim", "quantum_hardware"]
    classical_model: Literal[
        "logistic_regression", "random_forest", "rbf_svm_6pca"
    ] = "rbf_svm_6pca"
    sample_id: int | None = None
    variation_name: str | None = Field(default=None, max_length=240)
    variant_type: str = Field(min_length=1, max_length=120)
    start_grch38: float = Field(gt=0)
    variant_length: float = Field(ge=1)
    molecular_consequence: str = Field(default="", max_length=1000)
    shots: Literal[64, 128, 256] = 64
    backend_name: str | None = Field(default=None, min_length=2, max_length=64)


class ClassificationRunOut(BaseModel):
    id: int
    sample_id: int | None = None
    mode: Literal["classical", "quantum_sim", "quantum_hardware"]
    model_name: str
    input_features: dict[str, Any]
    predicted_label: Literal["Pathogenic", "Benign"] | None = None
    confidence: float | None = None
    expected_label: Literal["Pathogenic", "Benign"] | None = None
    is_correct: bool | None = None
    status: Literal["queued", "running", "completed", "failed", "cancelled"]
    ibm_backend: str | None = None
    ibm_job_ids: list[str] = Field(default_factory=list)
    shots: int | None = None
    ru_used: float | None = None
    latency_ms: int | None = None
    details: dict[str, Any] = Field(default_factory=dict)
    error_message: str | None = None
    created_at: datetime
    completed_at: datetime | None = None


class QuantumJobOut(BaseModel):
    id: int
    run_id: int | None = None
    sample_id: int | None = None
    provider: str
    backend_name: str
    ibm_job_id: str | None = None
    job_type: str
    n_qubits: int
    n_circuits: int
    shots: int
    status: Literal["queued", "running", "completed", "failed", "cancelled"]
    ru_estimated: float
    ru_used: float | None = None
    ru_source: Literal["estimated", "ibm_posted"]
    input_features: dict[str, Any] = Field(default_factory=dict)
    computed_result: dict[str, Any] = Field(default_factory=dict)
    error_message: str | None = None
    submitted_at: datetime
    completed_at: datetime | None = None


class ClassifyResponse(BaseModel):
    run: ClassificationRunOut
    quantum_job: QuantumJobOut | None = None
    ru_summary: RuSummaryOut | None = None


class QuantumJobsHistoryOut(BaseModel):
    ru_summary: RuSummaryOut
    jobs: list[QuantumJobOut]
