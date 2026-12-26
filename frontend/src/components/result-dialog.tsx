import { useCallback, useEffect, useState } from "react"
import {
  AlertCircleIcon,
  CheckCircle2Icon,
  ClockIcon,
  RadioIcon,
  RefreshCwIcon,
  XCircleIcon,
} from "lucide-react"

import {
  ApiError,
  refreshQuantumJob,
  type ClassificationRun,
  type QuantumJob,
} from "@/lib/api"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Progress, ProgressLabel, ProgressValue } from "@/components/ui/progress"
import { Separator } from "@/components/ui/separator"
import { Spinner } from "@/components/ui/spinner"

const POLL_INTERVAL_SECONDS = 30

interface ResultDialogProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  submitting: boolean
  pendingMode: "classical" | "quantum_sim" | "quantum_hardware"
  error: string | null
  run: ClassificationRun | null
  quantumJob: QuantumJob | null
  onJobUpdated?: (job: QuantumJob) => void
}

function isTerminalStatus(status: string | undefined): boolean {
  return (
    status === "completed" || status === "failed" || status === "cancelled"
  )
}

export function ResultDialog({
  open,
  onOpenChange,
  submitting,
  pendingMode,
  error,
  run,
  quantumJob,
  onJobUpdated,
}: ResultDialogProps) {
  const [countdown, setCountdown] = useState(POLL_INTERVAL_SECONDS)
  const [elapsedSeconds, setElapsedSeconds] = useState(0)
  const [checkingNow, setCheckingNow] = useState(false)
  const [pollError, setPollError] = useState<string | null>(null)

  const activeHardwareJob =
    quantumJob && !isTerminalStatus(quantumJob.status) ? quantumJob : null

  const pollNow = useCallback(async () => {
    if (!quantumJob || isTerminalStatus(quantumJob.status)) return
    setCheckingNow(true)
    setPollError(null)
    try {
      const updated = await refreshQuantumJob(quantumJob.id)
      onJobUpdated?.(updated)
      setCountdown(POLL_INTERVAL_SECONDS)
    } catch (err) {
      setPollError(
        err instanceof ApiError
          ? err.message
          : "Could not reach backend to poll IBM status. Will retry automatically."
      )
      setCountdown(POLL_INTERVAL_SECONDS)
    } finally {
      setCheckingNow(false)
    }
  }, [quantumJob, onJobUpdated])

  // Auto-poll every 30 seconds while the dialog is open and job is active
  useEffect(() => {
    if (!open || !activeHardwareJob) {
      return undefined
    }

    const timer = window.setInterval(() => {
      setElapsedSeconds((prev) => prev + 1)
      setCountdown((prev) => {
        if (prev <= 1) {
          void pollNow()
          return POLL_INTERVAL_SECONDS
        }
        return prev - 1
      })
    }, 1000)

    return () => {
      window.clearInterval(timer)
    }
  }, [open, activeHardwareJob, pollNow])

  const predictedLabel =
    run?.predicted_label ??
    (typeof quantumJob?.computed_result?.predicted_label === "string"
      ? (quantumJob.computed_result.predicted_label as "Pathogenic" | "Benign")
      : null)

  const confidence =
    run?.confidence ??
    (typeof quantumJob?.computed_result?.confidence === "number"
      ? (quantumJob.computed_result.confidence as number)
      : null)

  const decisionScore =
    typeof run?.details?.decision_score === "number"
      ? (run.details.decision_score as number)
      : typeof quantumJob?.computed_result?.decision_score === "number"
        ? (quantumJob.computed_result.decision_score as number)
        : null

  const kernelPreview = Array.isArray(run?.details?.kernel_preview)
    ? (run.details.kernel_preview as number[])
    : Array.isArray(quantumJob?.computed_result?.kernel_preview)
      ? (quantumJob.computed_result.kernel_preview as number[])
      : null

  const idealRef = quantumJob?.computed_result?.ideal_reference as
    | { predicted_label?: string; decision_score?: number }
    | undefined
  const classicalRef = quantumJob?.computed_result?.classical_reference as
    | { predicted_label?: string }
    | undefined

  const formatElapsed = (totalSec: number) => {
    const mins = Math.floor(totalSec / 60)
    const secs = totalSec % 60
    return mins > 0 ? `${mins}m ${secs}s` : `${secs}s`
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="w-[92vw] max-w-5xl sm:max-w-5xl max-h-[88vh] overflow-y-auto p-6">
        <DialogHeader>
          <div className="flex flex-wrap items-center gap-2 pr-8">
            <DialogTitle className="text-lg">
              {submitting
                ? pendingMode === "quantum_hardware"
                  ? "Submitting IBM Quantum job…"
                  : "Running variant classification…"
                : activeHardwareJob
                  ? `Quantum Job #${activeHardwareJob.id} — Processing`
                  : error
                    ? "Classification Error"
                    : "Classification Result"}
            </DialogTitle>
            {run && (
              <Badge variant="outline">
                {run.mode} · {run.model_name}
              </Badge>
            )}
          </div>
          <DialogDescription>
            {submitting
              ? pendingMode === "quantum_hardware"
                ? "Building 6-qubit overlap circuits and checking your RU balance."
                : "Encoding biological features and computing prediction on the backend."
              : activeHardwareJob
                ? "Your job is queued or running on IBM Quantum. This popup checks automatically every 30 seconds until completion."
                : "Computed output persisted to your backend Supabase history."}
          </DialogDescription>
        </DialogHeader>

        <div className="flex flex-col gap-6 py-2">
          {/* Initial Submission Loading */}
          {submitting && (
            <div className="flex min-h-64 flex-col items-center justify-center gap-4 rounded-xl border bg-muted/20 p-10 text-center">
              <Spinner className="size-8" />
              <div className="flex flex-col gap-1">
                <p className="text-base font-medium">
                  {pendingMode === "quantum_hardware"
                    ? "Preparing circuits & reserving RU credits…"
                    : pendingMode === "quantum_sim"
                      ? "Evaluating 6-qubit ZZFeatureMap statevector kernel…"
                      : "Running classical baseline inference…"}
                </p>
                <p className="text-sm text-muted-foreground">
                  Please wait a moment while the backend finishes.
                </p>
              </div>
            </div>
          )}

          {/* Error State */}
          {!submitting && error && (
            <Alert variant="destructive">
              <AlertCircleIcon />
              <AlertTitle>Could not complete check</AlertTitle>
              <AlertDescription>{error}</AlertDescription>
            </Alert>
          )}

          {/* Active Quantum Hardware Wait Timer */}
          {!submitting && activeHardwareJob && (
            <div className="flex flex-col gap-5 rounded-xl border border-warning/30 bg-warning/5 p-6">
              <div className="flex flex-col items-center justify-between gap-4 sm:flex-row">
                <div className="flex items-center gap-3">
                  <div className="flex size-12 items-center justify-center rounded-full border border-warning/35 bg-background text-warning">
                    <Spinner className="size-6" />
                  </div>
                  <div className="flex flex-col gap-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-base font-semibold">
                        Waiting for IBM Quantum ({activeHardwareJob.backend_name})
                      </span>
                      <Badge variant="warning">{activeHardwareJob.status}</Badge>
                    </div>
                    <p className="text-sm text-muted-foreground">
                      Automatically checking again in{" "}
                      <span className="font-semibold text-foreground tabular-nums">
                        {countdown}s
                      </span>{" "}
                      · Elapsed{" "}
                      <span className="tabular-nums">
                        {formatElapsed(elapsedSeconds)}
                      </span>
                    </p>
                  </div>
                </div>

                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={checkingNow}
                  onClick={() => void pollNow()}
                >
                  {checkingNow ? (
                    <Spinner data-icon="inline-start" />
                  ) : (
                    <RefreshCwIcon data-icon="inline-start" />
                  )}
                  Check now
                </Button>
              </div>

              <Progress
                value={Math.round(
                  ((POLL_INTERVAL_SECONDS - countdown) / POLL_INTERVAL_SECONDS) *
                    100
                )}
              >
                <ProgressLabel>Next automatic status poll</ProgressLabel>
                <ProgressValue>
                  {() => `${countdown}s`}
                </ProgressValue>
              </Progress>

              <div className="grid gap-3 sm:grid-cols-4">
                <div className="rounded-lg border bg-background p-3">
                  <p className="text-xs text-muted-foreground">Circuits</p>
                  <p className="mt-1 font-semibold tabular-nums">
                    {activeHardwareJob.n_circuits}
                  </p>
                </div>
                <div className="rounded-lg border bg-background p-3">
                  <p className="text-xs text-muted-foreground">Shots</p>
                  <p className="mt-1 font-semibold tabular-nums">
                    {activeHardwareJob.shots}
                  </p>
                </div>
                <div className="rounded-lg border bg-background p-3">
                  <p className="text-xs text-muted-foreground">Reserved RU</p>
                  <p className="mt-1 font-semibold tabular-nums">
                    {activeHardwareJob.ru_estimated.toFixed(4)} RU
                  </p>
                </div>
                <div className="rounded-lg border bg-background p-3">
                  <p className="text-xs text-muted-foreground">Estimated wait</p>
                  <p className="mt-1 flex items-center gap-1.5 font-semibold tabular-nums">
                    <ClockIcon aria-hidden="true" className="size-4" />
                    Queue dependent
                  </p>
                </div>
              </div>

              {activeHardwareJob.ibm_job_id && (
                <p className="font-mono text-xs text-muted-foreground break-all">
                  IBM Job ID: {activeHardwareJob.ibm_job_id}
                </p>
              )}

              {pollError && (
                <Alert variant="destructive">
                  <AlertCircleIcon />
                  <AlertTitle>Status check delayed</AlertTitle>
                  <AlertDescription>{pollError}</AlertDescription>
                </Alert>
              )}

              <p className="text-xs text-muted-foreground">
                You can safely close this window — the job stays tracked in
                History and reserves its estimated RU balance.
              </p>
            </div>
          )}

          {/* Completed Failure Message */}
          {!submitting &&
            quantumJob &&
            (quantumJob.status === "failed" ||
              quantumJob.status === "cancelled") && (
              <Alert variant="destructive">
                <AlertCircleIcon />
                <AlertTitle>Quantum job {quantumJob.status}</AlertTitle>
                <AlertDescription>
                  {quantumJob.error_message ??
                    "The hardware job did not produce a result."}
                </AlertDescription>
              </Alert>
            )}

          {/* Completed Prediction Result */}
          {!submitting && predictedLabel && (
            <div className="flex flex-col gap-5">
              <div className="grid gap-4 md:grid-cols-3">
                <div className="rounded-xl border bg-muted/20 p-5 md:col-span-2">
                  <p className="text-xs font-medium tracking-wide text-muted-foreground uppercase">
                    Predicted Classification
                  </p>
                  <div className="mt-3 flex flex-wrap items-center gap-3">
                    <Badge
                      variant={
                        predictedLabel === "Pathogenic"
                          ? "destructive"
                          : "success"
                      }
                      className="px-3 py-1 text-sm"
                    >
                      {predictedLabel}
                    </Badge>
                    {run?.expected_label && (
                      <Badge
                        variant={run.is_correct ? "success" : "destructive"}
                      >
                        {run.is_correct ? (
                          <CheckCircle2Icon data-icon="inline-start" />
                        ) : (
                          <XCircleIcon data-icon="inline-start" />
                        )}
                        Expected: {run.expected_label}
                      </Badge>
                    )}
                  </div>

                  {confidence !== null && (
                    <div className="mt-5">
                      <Progress value={Math.round(confidence * 100)}>
                        <ProgressLabel>Model confidence</ProgressLabel>
                        <ProgressValue />
                      </Progress>
                    </div>
                  )}
                </div>

                <div className="flex flex-col justify-between gap-3 rounded-xl border p-5">
                  <div>
                    <p className="text-xs text-muted-foreground">Execution</p>
                    <p className="mt-1 text-sm font-medium">
                      {run?.model_name ?? quantumJob?.backend_name}
                    </p>
                  </div>
                  <Separator />
                  <div className="grid grid-cols-2 gap-2 text-xs">
                    <div>
                      <p className="text-muted-foreground">Latency</p>
                      <p className="mt-0.5 font-medium tabular-nums">
                        {run?.latency_ms !== null && run?.latency_ms !== undefined
                          ? `${run.latency_ms} ms`
                          : quantumJob
                            ? "IBM Queue"
                            : "—"}
                      </p>
                    </div>
                    <div>
                      <p className="text-muted-foreground">RU Cost</p>
                      <p className="mt-0.5 font-medium tabular-nums">
                        {quantumJob
                          ? `${(quantumJob.ru_used ?? quantumJob.ru_estimated).toFixed(4)} (${quantumJob.ru_source === "ibm_posted" ? "posted" : "est."})`
                          : "0.0000"}
                      </p>
                    </div>
                  </div>
                </div>
              </div>

              {/* Hardware Reference Comparison */}
              {(idealRef?.predicted_label || classicalRef?.predicted_label) && (
                <div className="grid gap-3 sm:grid-cols-2">
                  {classicalRef?.predicted_label && (
                    <div className="flex items-center justify-between rounded-lg border p-4 text-sm">
                      <span className="text-muted-foreground">
                        Classical RBF SVM (6 PCA)
                      </span>
                      <Badge variant="outline">
                        {classicalRef.predicted_label}
                      </Badge>
                    </div>
                  )}
                  {idealRef?.predicted_label && (
                    <div className="flex items-center justify-between rounded-lg border p-4 text-sm">
                      <span className="text-muted-foreground">
                        Simulated QSVC (6 qubits)
                      </span>
                      <Badge variant="outline">
                        {idealRef.predicted_label}
                      </Badge>
                    </div>
                  )}
                </div>
              )}

              {/* Quantum Kernel Preview */}
              {kernelPreview && kernelPreview.length > 0 && (
                <div className="flex flex-col gap-3 rounded-xl border p-5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <RadioIcon
                        aria-hidden="true"
                        className="size-4 text-muted-foreground"
                      />
                      <span className="text-sm font-medium">
                        Quantum kernel overlap signature (first{" "}
                        {kernelPreview.length} support vectors)
                      </span>
                    </div>
                    {decisionScore !== null && (
                      <span className="text-xs text-muted-foreground tabular-nums">
                        decision score: {decisionScore.toFixed(4)}
                      </span>
                    )}
                  </div>
                  <div
                    className="flex h-32 items-end gap-1.5"
                    aria-label="Bar chart of quantum kernel overlap values"
                  >
                    {kernelPreview.map((value, idx) => (
                      <div
                        key={idx}
                        title={`SV ${idx + 1}: ${value.toFixed(4)}`}
                        className="flex-1 rounded-t-sm bg-quantum/85 transition-all"
                        style={{
                          height: `${Math.max(4, Math.min(100, value * 100))}%`,
                        }}
                      />
                    ))}
                  </div>
                </div>
              )}

              {/* Input Snapshot */}
              {(run?.input_features || quantumJob?.input_features) && (
                <div className="rounded-lg border bg-muted/20 p-4 text-xs">
                  <p className="mb-2 font-medium text-foreground">
                    Input Biological Features
                  </p>
                  <pre className="overflow-auto font-mono text-muted-foreground whitespace-pre-wrap">
                    {JSON.stringify(
                      run?.input_features ?? quantumJob?.input_features,
                      null,
                      2
                    )}
                  </pre>
                </div>
              )}
            </div>
          )}
        </div>

        <DialogFooter showCloseButton />
      </DialogContent>
    </Dialog>
  )
}
