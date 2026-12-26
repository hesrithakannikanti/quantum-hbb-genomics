import { useEffect, useMemo, useRef, useState, type FormEvent } from "react"
import {
  AlertCircleIcon,
  FlaskConicalIcon,
  LayersIcon,
  RadioIcon,
  SparklesIcon,
} from "lucide-react"

import { ResultDialog } from "@/components/result-dialog"
import type { SettingsTab } from "@/components/profile-settings-dialog"
import {
  ApiError,
  classifyVariant,
  getHbbSamples,
  type ClassificationRun,
  type ClassicalModelId,
  type ClassifyMode,
  type HbbSample,
  type QuantumJob,
  type RuSummary,
  type WorkspaceSummary,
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
import {
  Field,
  FieldDescription,
  FieldGroup,
  FieldLabel,
} from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { Skeleton } from "@/components/ui/skeleton"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"

interface LiveTestViewProps {
  summary: WorkspaceSummary | null
  ruSummary: RuSummary | null
  onRuSummaryChange: (next: RuSummary) => void
  onOpenSettings: (tab: SettingsTab) => void
}

const DEFAULT_VARIANT_TYPES = [
  "single nucleotide variant",
  "Deletion",
  "Duplication",
  "Indel",
  "Insertion",
  "copy number gain",
  "copy number loss",
]

const SHOTS_ITEMS = [
  { label: "64 shots (lowest RU)", value: "64" },
  { label: "128 shots (balanced)", value: "128" },
  { label: "256 shots (higher precision)", value: "256" },
]

export function LiveTestView({
  summary,
  ruSummary,
  onRuSummaryChange,
  onOpenSettings,
}: LiveTestViewProps) {
  const formCardRef = useRef<HTMLDivElement>(null)

  const [mode, setMode] = useState<ClassifyMode>("classical")
  const [classicalModel, setClassicalModel] =
    useState<ClassicalModelId>("rbf_svm_6pca")
  const [shots, setShots] = useState<"64" | "128" | "256">("64")

  // Sample picker state
  const [samples, setSamples] = useState<HbbSample[]>([])
  const [samplesLoading, setSamplesLoading] = useState(true)
  const [samplesError, setSamplesError] = useState<string | null>(null)
  const [labelFilter, setLabelFilter] = useState<"all" | "Pathogenic" | "Benign">(
    "all"
  )
  const [searchQuery, setSearchQuery] = useState("")
  const [selectedSample, setSelectedSample] = useState<HbbSample | null>(null)

  // Variant input state
  const [variationName, setVariationName] = useState("")
  const [variantType, setVariantType] = useState("single nucleotide variant")
  const [startGrch38, setStartGrch38] = useState("5226615")
  const [variantLength, setVariantLength] = useState("1")
  const [consequence, setConsequence] = useState("missense variant")

  // Result modal state
  const [resultOpen, setResultOpen] = useState(false)
  const [dialogKey, setDialogKey] = useState(0)
  const [submitting, setSubmitting] = useState(false)
  const [dialogError, setDialogError] = useState<string | null>(null)
  const [latestRun, setLatestRun] = useState<ClassificationRun | null>(null)
  const [latestJob, setLatestJob] = useState<QuantumJob | null>(null)

  useEffect(() => {
    let active = true
    async function loadSamples() {
      try {
        const data = await getHbbSamples({ allThreeOnly: true })
        if (active) setSamples(data)
      } catch (err) {
        if (active) {
          setSamplesError(
            err instanceof ApiError
              ? err.message
              : "Could not load pre-loaded HBB samples."
          )
        }
      } finally {
        if (active) setSamplesLoading(false)
      }
    }
    void loadSamples()
    return () => {
      active = false
    }
  }, [])

  const variantTypeItems = useMemo(() => {
    const types = summary?.model_meta.variant_types?.length
      ? summary.model_meta.variant_types
      : DEFAULT_VARIANT_TYPES
    return types.map((value) => ({ label: value, value }))
  }, [summary])

  const classicalModelItems = useMemo(() => {
    if (summary?.model_meta.classical_models?.length) {
      return summary.model_meta.classical_models.map((m) => ({
        label: m.label,
        value: m.id,
      }))
    }
    return [
      {
        label: "Logistic Regression (full features)",
        value: "logistic_regression",
      },
      { label: "Random Forest (full features)", value: "random_forest" },
      { label: "RBF SVM (6 PCA features)", value: "rbf_svm_6pca" },
    ]
  }, [summary])

  const filteredSamples = useMemo(() => {
    const query = searchQuery.trim().toLowerCase()
    return samples.filter((s) => {
      if (labelFilter !== "all" && s.ground_truth_label !== labelFilter) {
        return false
      }
      if (!query) return true
      return (
        s.variation_name.toLowerCase().includes(query) ||
        s.variant_type.toLowerCase().includes(query) ||
        s.molecular_consequence.toLowerCase().includes(query) ||
        String(s.clinvar_id).includes(query)
      )
    })
  }, [samples, labelFilter, searchQuery])

  const estimatedRu = useMemo(() => {
    if (!summary) return 0.11
    if (shots === "128") return summary.model_meta.estimated_ru_128_shots
    if (shots === "256") return summary.model_meta.estimated_ru_256_shots
    return summary.model_meta.estimated_ru_64_shots
  }, [summary, shots])

  function handleLoadSample(sample: HbbSample) {
    setSelectedSample(sample)
    setVariationName(sample.variation_name)
    setVariantType(sample.variant_type)
    setStartGrch38(String(sample.start_grch38))
    setVariantLength(String(sample.variant_length))
    setConsequence(sample.molecular_consequence)
    formCardRef.current?.scrollIntoView({ behavior: "smooth", block: "start" })
  }

  async function handleRun(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()

    const parsedStart = Number(startGrch38)
    const parsedLength = Number(variantLength)

    setDialogKey((k) => k + 1)
    setDialogError(null)
    setLatestRun(null)
    setLatestJob(null)
    setResultOpen(true)

    if (!Number.isFinite(parsedStart) || parsedStart <= 0) {
      setDialogError("Enter a valid positive GRCh38 start position.")
      return
    }
    if (!Number.isFinite(parsedLength) || parsedLength < 1) {
      setDialogError("Variant length must be at least 1 bp.")
      return
    }

    setSubmitting(true)
    try {
      const response = await classifyVariant({
        mode,
        classical_model: classicalModel,
        sample_id: selectedSample?.id ?? null,
        variation_name: variationName.trim() || "Custom HBB variant",
        variant_type: variantType,
        start_grch38: parsedStart,
        variant_length: parsedLength,
        molecular_consequence: consequence.trim(),
        shots: Number(shots) as 64 | 128 | 256,
      })
      setLatestRun(response.run)
      setLatestJob(response.quantum_job)
      if (response.ru_summary) {
        onRuSummaryChange(response.ru_summary)
      }
    } catch (err) {
      setDialogError(
        err instanceof ApiError
          ? err.message
          : "Classification failed. Please try again."
      )
    } finally {
      setSubmitting(false)
    }
  }

  function handleJobUpdated(updated: QuantumJob) {
    setLatestJob(updated)
    const computedLabel = updated.computed_result?.predicted_label
    const computedConf = updated.computed_result?.confidence
    if (
      updated.status === "completed" &&
      (computedLabel === "Pathogenic" || computedLabel === "Benign")
    ) {
      setLatestRun((prev) =>
        prev
          ? {
              ...prev,
              status: "completed",
              predicted_label: computedLabel,
              confidence:
                typeof computedConf === "number"
                  ? computedConf
                  : prev.confidence,
              ru_used: updated.ru_used ?? prev.ru_used,
              details: {
                ...prev.details,
                ...updated.computed_result,
              },
            }
          : prev
      )
    } else {
      setLatestRun((prev) =>
        prev
          ? {
              ...prev,
              status: updated.status,
              error_message: updated.error_message,
            }
          : prev
      )
    }
  }

  return (
    <div className="mx-auto flex w-full max-w-6xl flex-col gap-8 px-4 py-8 sm:px-6">
      {/* Clean Single Focused Check Card */}
      <Card ref={formCardRef} className="mx-auto w-full max-w-3xl">
        <CardHeader>
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="flex flex-col gap-1">
              <CardTitle className="text-xl">Live Variant Check</CardTitle>
              <CardDescription>
                Choose a mode, load a verified HBB sample below (or type custom
                values), and click Check to view results.
              </CardDescription>
            </div>
            {ruSummary && (
              <Badge variant="quantum" className="tabular-nums">
                {ruSummary.ru_remaining.toFixed(3)} RU available
              </Badge>
            )}
          </div>
        </CardHeader>

        <CardContent className="flex flex-col gap-6">
          <Tabs
            value={mode}
            onValueChange={(value) => {
              if (
                value === "classical" ||
                value === "quantum_sim" ||
                value === "quantum_hardware"
              ) {
                setMode(value)
              }
            }}
            className="w-full"
          >
            <TabsList className="grid w-full grid-cols-3">
              <TabsTrigger value="classical">
                <LayersIcon data-icon="inline-start" />
                Classical
              </TabsTrigger>
              <TabsTrigger value="quantum_sim">
                <SparklesIcon data-icon="inline-start" />
                Q-Simulator
              </TabsTrigger>
              <TabsTrigger value="quantum_hardware">
                <RadioIcon data-icon="inline-start" />
                Q-Hardware
              </TabsTrigger>
            </TabsList>

            <TabsContent value="classical" className="pt-4">
              <Field>
                <FieldLabel htmlFor="classical-model-select">
                  Classical model
                </FieldLabel>
                <Select
                  items={classicalModelItems}
                  value={classicalModel}
                  onValueChange={(val) => {
                    if (val) setClassicalModel(val as ClassicalModelId)
                  }}
                >
                  <SelectTrigger id="classical-model-select" className="w-full">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectGroup>
                      {classicalModelItems.map((item) => (
                        <SelectItem key={item.value} value={item.value}>
                          {item.label}
                        </SelectItem>
                      ))}
                    </SelectGroup>
                  </SelectContent>
                </Select>
              </Field>
            </TabsContent>

            <TabsContent value="quantum_sim" className="pt-4">
              <Alert variant="quantum">
                <SparklesIcon />
                <AlertTitle>Local 6-qubit statevector QSVC</AlertTitle>
                <AlertDescription>
                  Runs immediately on the backend CPU with zero IBM RU cost.
                </AlertDescription>
              </Alert>
            </TabsContent>

            <TabsContent value="quantum_hardware" className="flex flex-col gap-4 pt-4">
              {!summary?.credentials.configured ? (
                <Alert variant="warning">
                  <AlertCircleIcon />
                  <AlertTitle>IBM Quantum env keys not configured</AlertTitle>
                  <AlertDescription className="flex flex-wrap items-center justify-between gap-2">
                    <span>
                      Add your encrypted IBM Quantum API key and CRN in your
                      profile settings first.
                    </span>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      onClick={() => onOpenSettings("quantum")}
                    >
                      Open Quantum Env
                    </Button>
                  </AlertDescription>
                </Alert>
              ) : (
                <Alert variant="quantum">
                  <RadioIcon />
                  <AlertTitle>
                    IBM backend: {summary.credentials.preferred_backend}
                  </AlertTitle>
                  <AlertDescription>
                    Submits {summary.model_meta.n_support_vectors} circuits (~
                    {estimatedRu.toFixed(4)} RU). Progress polls automatically
                    every 30 seconds until completion.
                  </AlertDescription>
                </Alert>
              )}

              <Field>
                <FieldLabel htmlFor="hw-shots-select">Shots per circuit</FieldLabel>
                <Select
                  items={SHOTS_ITEMS}
                  value={shots}
                  onValueChange={(val) => {
                    if (val === "64" || val === "128" || val === "256") {
                      setShots(val)
                    }
                  }}
                >
                  <SelectTrigger id="hw-shots-select" className="w-full">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectGroup>
                      {SHOTS_ITEMS.map((item) => (
                        <SelectItem key={item.value} value={item.value}>
                          {item.label}
                        </SelectItem>
                      ))}
                    </SelectGroup>
                  </SelectContent>
                </Select>
              </Field>
            </TabsContent>
          </Tabs>

          <form onSubmit={handleRun} className="flex flex-col gap-5" noValidate>
            <FieldGroup>
              <Field>
                <div className="flex items-center justify-between gap-2">
                  <FieldLabel htmlFor="variant-name">
                    Variant name (display only)
                  </FieldLabel>
                  {selectedSample && (
                    <Button
                      type="button"
                      variant="ghost"
                      size="xs"
                      onClick={() => {
                        setSelectedSample(null)
                        setVariationName("")
                      }}
                    >
                      Clear sample
                    </Button>
                  )}
                </div>
                <Input
                  id="variant-name"
                  value={variationName}
                  onChange={(e) => setVariationName(e.target.value)}
                  placeholder="e.g., NM_000518.4(HBB):c.277C>A"
                />
                {selectedSample && (
                  <FieldDescription>
                    Loaded ClinVar #{selectedSample.clinvar_id} · known label:{" "}
                    {selectedSample.ground_truth_label} (excluded from model
                    input).
                  </FieldDescription>
                )}
              </Field>

              <div className="grid gap-4 sm:grid-cols-3">
                <Field>
                  <FieldLabel htmlFor="variant-type">Variant type</FieldLabel>
                  <Select
                    items={variantTypeItems}
                    value={variantType}
                    onValueChange={(val) => {
                      if (val) setVariantType(val)
                    }}
                  >
                    <SelectTrigger id="variant-type" className="w-full">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectGroup>
                        {variantTypeItems.map((item) => (
                          <SelectItem key={item.value} value={item.value}>
                            {item.label}
                          </SelectItem>
                        ))}
                      </SelectGroup>
                    </SelectContent>
                  </Select>
                </Field>

                <Field>
                  <FieldLabel htmlFor="start-grch38">GRCh38 start</FieldLabel>
                  <Input
                    id="start-grch38"
                    type="number"
                    min={1}
                    step={1}
                    value={startGrch38}
                    onChange={(e) => setStartGrch38(e.target.value)}
                    required
                  />
                </Field>

                <Field>
                  <FieldLabel htmlFor="variant-length">Length (bp)</FieldLabel>
                  <Input
                    id="variant-length"
                    type="number"
                    min={1}
                    step={1}
                    value={variantLength}
                    onChange={(e) => setVariantLength(e.target.value)}
                    required
                  />
                </Field>
              </div>

              <Field>
                <FieldLabel htmlFor="molecular-consequence">
                  Molecular consequence(s)
                </FieldLabel>
                <Input
                  id="molecular-consequence"
                  value={consequence}
                  onChange={(e) => setConsequence(e.target.value)}
                  placeholder="missense variant (separate multiple with ;)"
                />
              </Field>
            </FieldGroup>

            <Button
              type="submit"
              size="lg"
              variant={mode === "classical" ? "default" : "quantum"}
              className="w-full"
            >
              <FlaskConicalIcon data-icon="inline-start" />
              {mode === "quantum_hardware"
                ? `Check on IBM Quantum (~${estimatedRu.toFixed(3)} RU)`
                : "Check Variant"}
            </Button>
          </form>
        </CardContent>
      </Card>

      {/* Pre-loaded HBB Test Samples */}
      <Card>
        <CardHeader className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex flex-col gap-1">
            <CardTitle>Pre-loaded HBB Samples</CardTitle>
            <CardDescription>
              Verified real ClinVar variants ready to load with one click.
            </CardDescription>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Input
              aria-label="Filter samples"
              placeholder="Search variant or ClinVar ID…"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              className="w-full sm:w-56"
            />
            {(["all", "Pathogenic", "Benign"] as const).map((filter) => (
              <Button
                key={filter}
                type="button"
                size="sm"
                variant={labelFilter === filter ? "default" : "outline"}
                onClick={() => setLabelFilter(filter)}
              >
                {filter === "all" ? `All (${samples.length})` : filter}
              </Button>
            ))}
          </div>
        </CardHeader>

        <CardContent>
          {samplesLoading ? (
            <div className="flex flex-col gap-2">
              <Skeleton className="h-9 w-full" />
              <Skeleton className="h-9 w-full" />
              <Skeleton className="h-9 w-full" />
            </div>
          ) : samplesError ? (
            <Alert variant="destructive">
              <AlertCircleIcon />
              <AlertTitle>Samples unavailable</AlertTitle>
              <AlertDescription>{samplesError}</AlertDescription>
            </Alert>
          ) : filteredSamples.length === 0 ? (
            <p className="py-8 text-center text-sm text-muted-foreground">
              No matching samples found.
            </p>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>ClinVar</TableHead>
                  <TableHead>Variant</TableHead>
                  <TableHead>Type</TableHead>
                  <TableHead>Length</TableHead>
                  <TableHead>Label</TableHead>
                  <TableHead className="text-right">Action</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {filteredSamples.map((sample) => (
                  <TableRow
                    key={sample.id}
                    data-state={
                      selectedSample?.id === sample.id ? "selected" : undefined
                    }
                  >
                    <TableCell className="font-mono text-xs tabular-nums">
                      #{sample.clinvar_id}
                    </TableCell>
                    <TableCell className="max-w-sm truncate font-medium">
                      {sample.variation_name}
                    </TableCell>
                    <TableCell className="text-muted-foreground">
                      {sample.variant_type}
                    </TableCell>
                    <TableCell className="tabular-nums">
                      {sample.variant_length.toLocaleString()} bp
                    </TableCell>
                    <TableCell>
                      <Badge
                        variant={
                          sample.ground_truth_label === "Pathogenic"
                            ? "destructive"
                            : "success"
                        }
                      >
                        {sample.ground_truth_label}
                      </Badge>
                    </TableCell>
                    <TableCell className="text-right">
                      <Button
                        type="button"
                        size="sm"
                        variant={
                          selectedSample?.id === sample.id
                            ? "secondary"
                            : "outline"
                        }
                        onClick={() => handleLoadSample(sample)}
                      >
                        {selectedSample?.id === sample.id ? "Loaded" : "Load"}
                      </Button>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      {/* Near-fullscreen Result Popup with Automatic 30s Polling */}
      <ResultDialog
        key={dialogKey}
        open={resultOpen}
        onOpenChange={setResultOpen}
        submitting={submitting}
        pendingMode={mode}
        error={dialogError}
        run={latestRun}
        quantumJob={latestJob}
        onJobUpdated={handleJobUpdated}
      />
    </div>
  )
}
