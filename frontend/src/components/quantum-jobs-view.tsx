import { useCallback, useEffect, useState } from "react"
import { AlertCircleIcon, CpuIcon, EyeIcon, RefreshCwIcon } from "lucide-react"

import { ResultDialog } from "@/components/result-dialog"
import {
  ApiError,
  getClassificationRuns,
  getQuantumJobsHistory,
  type ClassificationRun,
  type QuantumJob,
  type RuSummary,
} from "@/lib/api"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card"
import { Progress, ProgressLabel, ProgressValue } from "@/components/ui/progress"
import { Skeleton } from "@/components/ui/skeleton"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"

interface QuantumJobsViewProps {
  onRuSummaryChange: (next: RuSummary) => void
}

function statusBadgeVariant(
  status: string
): "success" | "warning" | "destructive" | "outline" {
  if (status === "completed") return "success"
  if (status === "failed") return "destructive"
  if (status === "running" || status === "queued") return "warning"
  return "outline"
}

function modeBadgeVariant(
  mode: string
): "classical" | "quantum" | "warning" | "outline" {
  if (mode === "classical") return "classical"
  if (mode === "quantum_sim") return "quantum"
  if (mode === "quantum_hardware") return "warning"
  return "outline"
}

export function QuantumJobsView({ onRuSummaryChange }: QuantumJobsViewProps) {
  const [ruSummary, setRuSummary] = useState<RuSummary | null>(null)
  const [jobs, setJobs] = useState<QuantumJob[]>([])
  const [runs, setRuns] = useState<ClassificationRun[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const [inspectedJob, setInspectedJob] = useState<QuantumJob | null>(null)
  const [inspectedRun, setInspectedRun] = useState<ClassificationRun | null>(
    null
  )
  const [dialogOpen, setDialogOpen] = useState(false)
  const [dialogKey, setDialogKey] = useState(0)

  const loadAll = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [jobsPayload, runsPayload] = await Promise.all([
        getQuantumJobsHistory(50),
        getClassificationRuns(50),
      ])
      setRuSummary(jobsPayload.ru_summary)
      setJobs(jobsPayload.jobs)
      setRuns(runsPayload)
      onRuSummaryChange(jobsPayload.ru_summary)
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : "Could not load history from the backend."
      )
    } finally {
      setLoading(false)
    }
  }, [onRuSummaryChange])

  useEffect(() => {
    let active = true
    async function initialLoad() {
      try {
        const [jobsPayload, runsPayload] = await Promise.all([
          getQuantumJobsHistory(50),
          getClassificationRuns(50),
        ])
        if (active) {
          setRuSummary(jobsPayload.ru_summary)
          setJobs(jobsPayload.jobs)
          setRuns(runsPayload)
          onRuSummaryChange(jobsPayload.ru_summary)
        }
      } catch (err) {
        if (active) {
          setError(
            err instanceof ApiError
              ? err.message
              : "Could not load history from the backend."
          )
        }
      } finally {
        if (active) setLoading(false)
      }
    }
    void initialLoad()
    return () => {
      active = false
    }
  }, [onRuSummaryChange])

  function openJobInspector(job: QuantumJob) {
    const linkedRun = runs.find((r) => r.id === job.run_id) ?? null
    setInspectedJob(job)
    setInspectedRun(linkedRun)
    setDialogKey((k) => k + 1)
    setDialogOpen(true)
  }

  function openRunInspector(run: ClassificationRun) {
    const linkedJob = jobs.find((j) => j.run_id === run.id) ?? null
    setInspectedRun(run)
    setInspectedJob(linkedJob)
    setDialogKey((k) => k + 1)
    setDialogOpen(true)
  }

  const usedPercent = ruSummary
    ? Math.min(
        100,
        Math.round(
          ((ruSummary.ru_spent + ruSummary.ru_reserved) /
            Math.max(0.0001, ruSummary.ru_budget)) *
            100
        )
      )
    : 0

  return (
    <div className="mx-auto flex w-full max-w-7xl flex-col gap-6 px-4 py-8 sm:px-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="flex flex-col gap-1">
          <h1 className="text-2xl font-semibold tracking-tight">History</h1>
          <p className="text-sm text-muted-foreground">
            Remaining RU credits computed from previous quantum jobs and full
            classification run history.
          </p>
        </div>
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={loading}
          onClick={() => void loadAll()}
        >
          <RefreshCwIcon data-icon="inline-start" />
          Reload
        </Button>
      </div>

      {error && (
        <Alert variant="destructive">
          <AlertCircleIcon />
          <AlertTitle>Error loading history</AlertTitle>
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}

      {/* RU Credit Balance */}
      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <CpuIcon
              aria-hidden="true"
              className="size-4 text-muted-foreground"
            />
            <CardTitle>RU Credit Balance</CardTitle>
          </div>
          <CardDescription>
            Profiles start with 10.0000 RU. Remaining balance equals budget
            minus posted spend and active reservations.
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-5">
          {loading && !ruSummary ? (
            <Skeleton className="h-20 w-full" />
          ) : (
            <>
              <Progress value={usedPercent}>
                <ProgressLabel>Budget consumed &amp; reserved</ProgressLabel>
                <ProgressValue />
              </Progress>

              <div className="grid gap-3 sm:grid-cols-4">
                <div className="rounded-lg border p-3.5">
                  <p className="text-xs text-muted-foreground">Profile budget</p>
                  <p className="mt-1 text-xl font-semibold tabular-nums">
                    {(ruSummary?.ru_budget ?? 10).toFixed(4)} RU
                  </p>
                </div>
                <div className="rounded-lg border p-3.5">
                  <p className="text-xs text-muted-foreground">Spent</p>
                  <p className="mt-1 text-xl font-semibold tabular-nums">
                    {(ruSummary?.ru_spent ?? 0).toFixed(4)} RU
                  </p>
                </div>
                <div className="rounded-lg border p-3.5">
                  <p className="text-xs text-muted-foreground">Reserved</p>
                  <p className="mt-1 text-xl font-semibold tabular-nums">
                    {(ruSummary?.ru_reserved ?? 0).toFixed(4)} RU
                  </p>
                </div>
                <div className="rounded-lg border border-primary/25 bg-primary/5 p-3.5">
                  <p className="text-xs text-muted-foreground">Remaining</p>
                  <p className="mt-1 text-xl font-semibold text-primary tabular-nums">
                    {(ruSummary?.ru_remaining ?? 10).toFixed(4)} RU
                  </p>
                </div>
              </div>
            </>
          )}
        </CardContent>
      </Card>

      {/* Quantum Jobs */}
      <Card>
        <CardHeader>
          <CardTitle>Quantum Hardware Jobs ({jobs.length})</CardTitle>
          <CardDescription>
            Click View on any active job to watch automatic 30-second IBM status
            polling.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {loading ? (
            <div className="flex flex-col gap-2">
              <Skeleton className="h-9 w-full" />
              <Skeleton className="h-9 w-full" />
            </div>
          ) : jobs.length === 0 ? (
            <p className="py-8 text-center text-sm text-muted-foreground">
              No quantum hardware jobs yet. Run one from Live Test → Q-Hardware.
            </p>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>ID</TableHead>
                  <TableHead>Backend</TableHead>
                  <TableHead>Circuits / Shots</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead>RU</TableHead>
                  <TableHead>Result</TableHead>
                  <TableHead>Submitted</TableHead>
                  <TableHead className="text-right">Action</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {jobs.map((job) => {
                  const predicted = job.computed_result?.predicted_label
                  return (
                    <TableRow key={job.id}>
                      <TableCell className="font-mono text-xs tabular-nums">
                        #{job.id}
                      </TableCell>
                      <TableCell>{job.backend_name}</TableCell>
                      <TableCell className="text-muted-foreground tabular-nums">
                        {job.n_circuits} × {job.shots}
                      </TableCell>
                      <TableCell>
                        <Badge variant={statusBadgeVariant(job.status)}>
                          {job.status}
                        </Badge>
                      </TableCell>
                      <TableCell className="tabular-nums">
                        {(job.ru_used ?? job.ru_estimated).toFixed(4)}{" "}
                        <span className="text-xs text-muted-foreground">
                          ({job.ru_source === "ibm_posted" ? "posted" : "est."})
                        </span>
                      </TableCell>
                      <TableCell>
                        {typeof predicted === "string" ? (
                          <Badge
                            variant={
                              predicted === "Pathogenic"
                                ? "destructive"
                                : "success"
                            }
                          >
                            {predicted}
                          </Badge>
                        ) : (
                          "—"
                        )}
                      </TableCell>
                      <TableCell className="text-xs text-muted-foreground tabular-nums">
                        {new Date(job.submitted_at).toLocaleString()}
                      </TableCell>
                      <TableCell className="text-right">
                        <Button
                          type="button"
                          variant="outline"
                          size="xs"
                          onClick={() => openJobInspector(job)}
                        >
                          <EyeIcon data-icon="inline-start" />
                          {job.status === "queued" || job.status === "running"
                            ? "Watch"
                            : "View"}
                        </Button>
                      </TableCell>
                    </TableRow>
                  )
                })}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      {/* All Runs */}
      <Card>
        <CardHeader>
          <CardTitle>All Classification Runs ({runs.length})</CardTitle>
          <CardDescription>
            History across Classical, Quantum Simulator, and Quantum Hardware
            modes.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {loading ? (
            <Skeleton className="h-24 w-full" />
          ) : runs.length === 0 ? (
            <p className="py-6 text-center text-sm text-muted-foreground">
              No runs recorded yet.
            </p>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>ID</TableHead>
                  <TableHead>Mode</TableHead>
                  <TableHead>Variant</TableHead>
                  <TableHead>Prediction</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead>When</TableHead>
                  <TableHead className="text-right">Action</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {runs.map((run) => (
                  <TableRow key={run.id}>
                    <TableCell className="font-mono text-xs tabular-nums">
                      #{run.id}
                    </TableCell>
                    <TableCell>
                      <Badge variant={modeBadgeVariant(run.mode)}>
                        {run.mode}
                      </Badge>
                    </TableCell>
                    <TableCell className="max-w-[240px] truncate">
                      {String(run.input_features?.variation_name ?? "Custom")}
                    </TableCell>
                    <TableCell>
                      {run.predicted_label ? (
                        <Badge
                          variant={
                            run.predicted_label === "Pathogenic"
                              ? "destructive"
                              : "success"
                          }
                        >
                          {run.predicted_label}
                        </Badge>
                      ) : (
                        "—"
                      )}
                    </TableCell>
                    <TableCell>
                      <Badge variant={statusBadgeVariant(run.status)}>
                        {run.status}
                      </Badge>
                    </TableCell>
                    <TableCell className="text-xs text-muted-foreground tabular-nums">
                      {new Date(run.created_at).toLocaleString()}
                    </TableCell>
                    <TableCell className="text-right">
                      <Button
                        type="button"
                        variant="ghost"
                        size="xs"
                        onClick={() => openRunInspector(run)}
                      >
                        <EyeIcon data-icon="inline-start" />
                        View
                      </Button>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      <ResultDialog
        key={dialogKey}
        open={dialogOpen}
        onOpenChange={setDialogOpen}
        submitting={false}
        pendingMode={inspectedRun?.mode ?? "quantum_hardware"}
        error={null}
        run={inspectedRun}
        quantumJob={inspectedJob}
        onJobUpdated={(updated) => {
          setInspectedJob(updated)
          void loadAll()
        }}
      />
    </div>
  )
}
