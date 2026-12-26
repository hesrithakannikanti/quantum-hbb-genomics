const rawApiBaseUrl = import.meta.env.VITE_API_BASE_URL as string | undefined
const API_BASE_URL = (rawApiBaseUrl ?? "http://localhost:8000").replace(
  /\/+$/,
  ""
)

export interface AuthUser {
  id: string
  email: string
  name: string
  email_verified: boolean
}

export interface RegisterPayload {
  name: string
  email: string
  password: string
}

export interface RegisterResult {
  needs_verification: boolean
  message: string
  user: AuthUser | null
}

export interface LoginPayload {
  email: string
  password: string
}

export interface VerifyEmailPayload {
  type?: "signup" | "email"
  token_hash?: string
  email?: string
  token?: string
}

export type ClassifyMode = "classical" | "quantum_sim" | "quantum_hardware"
export type ClassicalModelId =
  | "logistic_regression"
  | "random_forest"
  | "rbf_svm_6pca"

export interface RuSummary {
  ru_budget: number
  ru_spent: number
  ru_reserved: number
  ru_remaining: number
  total_jobs: number
  completed_jobs: number
  active_jobs: number
  failed_jobs: number
}

export interface QuantumCredentialsStatus {
  configured: boolean
  provider: string
  key_hint: string | null
  preferred_backend: string
  max_ru_cap: number
  is_active: boolean
  last_verified_at: string | null
  updated_at: string | null
}

export interface QuantumCredentialsUpsertPayload {
  api_key?: string
  instance_crn?: string
  preferred_backend: string
  max_ru_cap: number
}

export interface QuantumConnectionCheck {
  backend_name: string
  operational: boolean
  ready: boolean
  num_qubits: number
  pending_jobs: number
  max_experiments: number
  status_msg: string
}

export interface ModelMeta {
  n_qubits: number
  n_support_vectors: number
  n_features: number
  variant_types: string[]
  consequence_vocab: string[]
  estimated_ru_64_shots: number
  estimated_ru_128_shots: number
  estimated_ru_256_shots: number
  classical_models: Array<{ id: string; label: string }>
  n_train: number
  n_test: number
}

export interface WorkspaceSummary {
  ru_summary: RuSummary
  credentials: QuantumCredentialsStatus
  model_meta: ModelMeta
  encryption_configured: boolean
}

export interface HbbSample {
  id: number
  clinvar_id: number
  variation_name: string
  variant_type: string
  chromosome: string
  start_grch38: number
  stop_grch38: number | null
  variant_length: number
  molecular_consequence: string
  traits: string | null
  review_status: string | null
  ground_truth_label: "Pathogenic" | "Benign"
  test_index: number | null
  classical_prediction: string | null
  quantum_sim_prediction: string | null
  quantum_hw_prediction: string | null
  classical_correct: boolean | null
  quantum_sim_correct: boolean | null
  quantum_hw_correct: boolean | null
  all_three_correct: boolean
}

export interface ClassifyPayload {
  mode: ClassifyMode
  classical_model: ClassicalModelId
  sample_id?: number | null
  variation_name?: string
  variant_type: string
  start_grch38: number
  variant_length: number
  molecular_consequence: string
  shots: 64 | 128 | 256
  backend_name?: string
}

export interface ClassificationRun {
  id: number
  sample_id: number | null
  mode: ClassifyMode
  model_name: string
  input_features: Record<string, unknown>
  predicted_label: "Pathogenic" | "Benign" | null
  confidence: number | null
  expected_label: "Pathogenic" | "Benign" | null
  is_correct: boolean | null
  status: "queued" | "running" | "completed" | "failed" | "cancelled"
  ibm_backend: string | null
  ibm_job_ids: string[]
  shots: number | null
  ru_used: number | null
  latency_ms: number | null
  details: Record<string, unknown>
  error_message: string | null
  created_at: string
  completed_at: string | null
}

export interface QuantumJob {
  id: number
  run_id: number | null
  sample_id: number | null
  provider: string
  backend_name: string
  ibm_job_id: string | null
  job_type: string
  n_qubits: number
  n_circuits: number
  shots: number
  status: "queued" | "running" | "completed" | "failed" | "cancelled"
  ru_estimated: number
  ru_used: number | null
  ru_source: "estimated" | "ibm_posted"
  input_features: Record<string, unknown>
  computed_result: Record<string, unknown>
  error_message: string | null
  submitted_at: string
  completed_at: string | null
}

export interface ClassifyResponse {
  run: ClassificationRun
  quantum_job: QuantumJob | null
  ru_summary: RuSummary | null
}

export interface QuantumJobsHistory {
  ru_summary: RuSummary
  jobs: QuantumJob[]
}

export class ApiError extends Error {
  status: number
  code: string

  constructor(status: number, code: string, message: string) {
    super(message)
    this.name = "ApiError"
    this.status = status
    this.code = code
  }
}

interface ErrorPayload {
  detail?:
    | string
    | { code?: string; message?: string }
    | Array<{ msg?: string; loc?: Array<string | number> }>
}

function parseApiError(status: number, body: ErrorPayload | null): ApiError {
  const detail = body?.detail
  if (typeof detail === "string" && detail.trim()) {
    return new ApiError(status, "request_failed", detail)
  }
  if (detail && !Array.isArray(detail) && typeof detail === "object") {
    return new ApiError(
      status,
      detail.code ?? "request_failed",
      detail.message ?? "Request failed. Please try again."
    )
  }
  if (Array.isArray(detail) && detail.length > 0) {
    const firstMsg = detail[0]?.msg ?? "Please check your input and try again."
    return new ApiError(status, "validation_error", firstMsg)
  }
  return new ApiError(
    status,
    "request_failed",
    "Something went wrong. Please try again."
  )
}

async function apiRequest<T>(path: string, init: RequestInit = {}): Promise<T> {
  let response: Response
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      ...init,
      credentials: "include",
      headers: {
        Accept: "application/json",
        ...(init.body ? { "Content-Type": "application/json" } : {}),
        ...init.headers,
      },
    })
  } catch {
    throw new ApiError(
      0,
      "network_error",
      "Cannot reach the backend server. Check that it is running and try again."
    )
  }

  const payload: unknown = await response.json().catch(() => null)

  if (!response.ok) {
    throw parseApiError(response.status, payload as ErrorPayload | null)
  }

  return payload as T
}

export async function getCurrentUser(): Promise<AuthUser | null> {
  try {
    const data = await apiRequest<{ user: AuthUser }>("/api/auth/me", {
      method: "GET",
    })
    return data.user
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) {
      return null
    }
    throw error
  }
}

export function registerUser(payload: RegisterPayload): Promise<RegisterResult> {
  return apiRequest<RegisterResult>("/api/auth/register", {
    method: "POST",
    body: JSON.stringify(payload),
  })
}

export async function loginUser(payload: LoginPayload): Promise<AuthUser> {
  const data = await apiRequest<{ user: AuthUser }>("/api/auth/login", {
    method: "POST",
    body: JSON.stringify(payload),
  })
  return data.user
}

export async function logoutUser(): Promise<void> {
  await apiRequest<{ message: string }>("/api/auth/logout", {
    method: "POST",
  })
}

export async function resendVerification(email: string): Promise<string> {
  const data = await apiRequest<{ message: string }>(
    "/api/auth/resend-verification",
    {
      method: "POST",
      body: JSON.stringify({ email }),
    }
  )
  return data.message
}

export async function verifyEmail(
  payload: VerifyEmailPayload
): Promise<AuthUser> {
  const data = await apiRequest<{ user: AuthUser }>("/api/auth/verify", {
    method: "POST",
    body: JSON.stringify(payload),
  })
  return data.user
}

export function getWorkspaceSummary(): Promise<WorkspaceSummary> {
  return apiRequest<WorkspaceSummary>("/api/workspace/summary", {
    method: "GET",
  })
}

export interface ProfileUpdateResult {
  user_id: string
  full_name: string
  email: string
  default_ru_budget: number
}

export function updateProfile(fullName: string): Promise<ProfileUpdateResult> {
  return apiRequest<ProfileUpdateResult>("/api/profile", {
    method: "PATCH",
    body: JSON.stringify({ full_name: fullName }),
  })
}

export function saveQuantumCredentials(
  payload: QuantumCredentialsUpsertPayload
): Promise<QuantumCredentialsStatus> {
  return apiRequest<QuantumCredentialsStatus>("/api/quantum-credentials", {
    method: "PUT",
    body: JSON.stringify(payload),
  })
}

export function verifyQuantumCredentials(): Promise<QuantumConnectionCheck> {
  return apiRequest<QuantumConnectionCheck>(
    "/api/quantum-credentials/verify",
    { method: "POST" }
  )
}

export function deleteQuantumCredentials(): Promise<{ message: string }> {
  return apiRequest<{ message: string }>("/api/quantum-credentials", {
    method: "DELETE",
  })
}

export function getHbbSamples(options?: {
  allThreeOnly?: boolean
  label?: "Pathogenic" | "Benign"
}): Promise<HbbSample[]> {
  const params = new URLSearchParams()
  if (options?.allThreeOnly !== undefined) {
    params.set("all_three_only", String(options.allThreeOnly))
  }
  if (options?.label) {
    params.set("label", options.label)
  }
  const query = params.toString()
  return apiRequest<HbbSample[]>(`/api/samples${query ? `?${query}` : ""}`, {
    method: "GET",
  })
}

export function classifyVariant(
  payload: ClassifyPayload
): Promise<ClassifyResponse> {
  return apiRequest<ClassifyResponse>("/api/classify", {
    method: "POST",
    body: JSON.stringify(payload),
  })
}

export function getClassificationRuns(
  limit = 50
): Promise<ClassificationRun[]> {
  return apiRequest<ClassificationRun[]>(
    `/api/classification-runs?limit=${limit}`,
    { method: "GET" }
  )
}

export function getQuantumJobsHistory(
  limit = 50
): Promise<QuantumJobsHistory> {
  return apiRequest<QuantumJobsHistory>(`/api/quantum-jobs?limit=${limit}`, {
    method: "GET",
  })
}

export function refreshQuantumJob(jobId: number): Promise<QuantumJob> {
  return apiRequest<QuantumJob>(`/api/quantum-jobs/${jobId}/refresh`, {
    method: "POST",
  })
}
