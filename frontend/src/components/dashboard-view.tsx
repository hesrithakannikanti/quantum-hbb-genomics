import { useState } from "react"
import { ArrowRightIcon, PauseIcon, PlayIcon } from "lucide-react"

import { AccuracyShowcase } from "@/components/accuracy-showcase"
import type { AppPage } from "@/components/site-header"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import {
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
} from "@/components/ui/card"
import { Separator } from "@/components/ui/separator"
import { cn } from "cn"

interface DashboardViewProps {
  userName: string
  onNavigate: (page: AppPage) => void
}

type StageTone = "primary" | "classical" | "quantum" | "warning" | "success"

interface PipelineStage {
  id: string
  step: string
  tone: StageTone
  title: string
  tip: string
  subtitle: string
  detail: string
  highlights: string[]
}

const TONE_COLOR_VAR: Record<StageTone, string> = {
  primary: "var(--primary)",
  classical: "var(--classical)",
  quantum: "var(--quantum)",
  warning: "var(--warning)",
  success: "var(--success)",
}

const TONE_BADGE_VARIANT: Record<
  StageTone,
  "default" | "classical" | "quantum" | "warning" | "success"
> = {
  primary: "default",
  classical: "classical",
  quantum: "quantum",
  warning: "warning",
  success: "success",
}

const TONE_RING_CLASS: Record<StageTone, string> = {
  primary: "ring-2 ring-primary",
  classical: "ring-2 ring-classical",
  quantum: "ring-2 ring-quantum",
  warning: "ring-2 ring-warning",
  success: "ring-2 ring-success",
}

const TONE_LEFT_BORDER: Record<StageTone, string> = {
  primary: "border-l-4 border-l-primary",
  classical: "border-l-4 border-l-classical",
  quantum: "border-l-4 border-l-quantum",
  warning: "border-l-4 border-l-warning",
  success: "border-l-4 border-l-success",
}

const PIPELINE_STAGES: PipelineStage[] = [
  {
    id: "input",
    step: "01",
    tone: "primary",
    title: "ClinVar HBB Variant Input",
    tip: "Reads biological chr11 coordinates & consequence tokens — clinical labels stay excluded.",
    subtitle: "Real human beta-globin variant data",
    detail:
      "Each test variant comes from NCBI ClinVar on chromosome 11 (HBB gene). Only biological and genomic fields enter the models. Clinical significance, review status, and trait descriptions are stored solely for reference so predictions never leak ground truth.",
    highlights: [
      "GRCh38 start locus and variant length (bp)",
      "Variant type (SNV, deletion, duplication, indel, CNV)",
      "Molecular consequence tokens (missense, intron, frameshift, splice)",
    ],
  },
  {
    id: "features",
    step: "02",
    tone: "primary",
    title: "Feature Engineering & Encoding",
    tip: "Transforms variant fields via log scaling, one-hot encoding, PCA (6), and angles [0, 1.2].",
    subtitle: "Leakage-safe preprocessing fitted on training data",
    detail:
      "Raw fields are converted into a numerical vector strictly using scalers and vocabularies fitted on the training fold. Log scaling stabilizes large structural deletions, one-hot matrices capture variant categories, and 6-component PCA compresses the signal into rotation angles suitable for 6 qubits.",
    highlights: [
      "log1p(variant_length) paired with GRCh38 locus",
      "Multi-label consequence encoding + variant type dummies",
      "StandardScaler → PCA (6) → MinMaxScaler to [0, 1.2]",
    ],
  },
  {
    id: "classical",
    step: "03A",
    tone: "classical",
    title: "Classical Baselines",
    tip: "Fast CPU inference using Logistic Regression, Random Forest, or RBF SVM (6 PCA).",
    subtitle: "Deterministic reference classifiers",
    detail:
      "Classical baselines give instant predictions alongside quantum approaches. Logistic Regression and Random Forest read the full biological feature matrix directly, while RBF SVM operates on the exact same six compressed coordinates passed to the quantum circuits.",
    highlights: [
      "Logistic Regression (standardized full features)",
      "Random Forest ensemble (raw biological features)",
      "RBF SVM (6 PCA coordinates, apples-to-apples)",
    ],
  },
  {
    id: "sim",
    step: "03B",
    tone: "quantum",
    title: "Quantum Simulator (QSVC)",
    tip: "Computes exact 6-qubit ZZFeatureMap statevector overlaps locally — zero RU cost.",
    subtitle: "Local exact fidelity kernel on CPU",
    detail:
      "Compressed angles parameterize a 6-qubit linearly entangled ZZFeatureMap circuit. The backend computes exact statevector inner products against training support vectors to build a fidelity kernel without waiting in hardware queues or consuming RU credits.",
    highlights: [
      "ZZFeatureMap (6 qubits, linear entanglement, reps = 1)",
      "Exact fidelity overlap K(x, y) = |⟨φ(x)|φ(y)⟩|²",
      "Precomputed-kernel SVM decision score & overlap profile",
    ],
  },
  {
    id: "hardware",
    step: "03C",
    tone: "warning",
    title: "IBM Quantum Hardware",
    tip: "Sends compute-uncompute ZZ(x)·ZZ†(xᵢ) circuits to IBM via SamplerV2 with RU guards.",
    subtitle: "Live QPU execution using your encrypted credentials",
    detail:
      "When you choose Q-Hardware, the backend creates one overlap circuit per support vector, verifies your per-job RU cap and remaining profile credit balance, and submits the batch to IBM Quantum using your Fernet-encrypted API key and CRN. Progress polls automatically inside the result window until finished.",
    highlights: [
      "Overlap estimated from measured all-zero state (|000000⟩)",
      "Pre-submission checks against RU balance and per-job cap",
      "Automatic status polling & IBM job ID tracking",
    ],
  },
  {
    id: "ledger",
    step: "04",
    tone: "success",
    title: "Supabase History & RU Ledger",
    tip: "Persists every run, computed quantum kernel output, and remaining RU credit balance.",
    subtitle: "Backend-only persistence & credit accounting",
    detail:
      "All results and quantum job outputs flow exclusively through the FastAPI backend into Supabase Postgres. Every profile starts with a default 10.0000 RU credit budget, and remaining credits are computed dynamically from posted spend and active reservations.",
    highlights: [
      "Browser stores only the backend URL — no keys or tokens",
      "Per-user credentials stay Fernet-encrypted in Supabase",
      "Full run history & computed outputs available in History",
    ],
  },
]

export function DashboardView({ userName, onNavigate }: DashboardViewProps) {
  const [playing, setPlaying] = useState(true)
  const [hoveredStageId, setHoveredStageId] = useState<string | null>(null)
  const [selectedStageId, setSelectedStageId] = useState<string | null>(null)

  const hoveredStage =
    PIPELINE_STAGES.find((stage) => stage.id === hoveredStageId) ?? null

  const isHighlighted = (id: string) =>
    hoveredStageId === id || selectedStageId === id

  function focusStageDetail(id: string) {
    setSelectedStageId(id)
    document
      .getElementById(`stage-detail-${id}`)
      ?.scrollIntoView({ behavior: "smooth", block: "center" })
  }

  return (
    <div className="mx-auto flex w-full max-w-7xl flex-col gap-10 px-4 py-8 sm:px-6">
      {/* Header */}
      <section className="flex flex-col gap-2.5">
        <div className="flex flex-wrap items-center gap-2">
          <Badge variant="secondary">Welcome, {userName}</Badge>
          <Badge variant="quantum">6-Qubit QSVC</Badge>
          <Badge variant="success">HBB Beta-Globin</Badge>
        </div>
        <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">
          How Quantum HBB Genomics Works
        </h1>
        <p className="max-w-3xl text-sm leading-relaxed text-muted-foreground sm:text-base">
          An interactive overview of how real human beta-globin (HBB) genetic
          variants travel through preprocessing into classical machine learning,
          a local 6-qubit quantum simulator, and real IBM Quantum hardware.
        </p>
      </section>

      {/* Achieved Benchmark Accuracy Showcase (0 -> target count-up) */}
      <AccuracyShowcase />

      {/* Wide Color-Coded Animated Pipeline Flowchart */}
      <Card className="w-full">
        <CardHeader className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex flex-col gap-1">
            <CardTitle>Pipeline Architecture</CardTitle>
            <CardDescription>
              Hover any stage for a quick tip, or click to jump to its detailed
              explanation below.
            </CardDescription>
          </div>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => setPlaying((prev) => !prev)}
          >
            {playing ? (
              <PauseIcon data-icon="inline-start" />
            ) : (
              <PlayIcon data-icon="inline-start" />
            )}
            {playing ? "Pause" : "Play"}
          </Button>
        </CardHeader>

        <CardContent className="flex flex-col gap-4">
          <div
            className={cn(
              "relative w-full overflow-x-auto rounded-lg border bg-muted/30 p-3 sm:p-5",
              !playing && "pipeline-paused"
            )}
          >
            <svg
              viewBox="0 0 1120 390"
              role="img"
              aria-label="Color-coded animated flowchart showing how an HBB variant flows from ClinVar input through feature engineering into classical models, a 6-qubit quantum simulator, and IBM Quantum hardware before persisting results and RU usage."
              className="h-auto w-full min-w-[820px]"
            >
              {/* Input -> Features (Primary teal) */}
              <path
                d="M 218 195 L 288 195"
                fill="none"
                stroke="var(--border)"
                strokeWidth="3.5"
              />
              <path
                d="M 218 195 L 288 195"
                fill="none"
                stroke="var(--primary)"
                strokeWidth="2.5"
                className="pipeline-flow-line"
              />

              {/* Features -> Classical (Slate-blue) */}
              <path
                d="M 488 175 C 535 175, 520 75, 578 75"
                fill="none"
                stroke="var(--border)"
                strokeWidth="3.5"
              />
              <path
                d="M 488 175 C 535 175, 520 75, 578 75"
                fill="none"
                stroke="var(--classical)"
                strokeWidth="2.5"
                className="pipeline-flow-line"
              />

              {/* Features -> Q-Simulator (Quantum cobalt-violet) */}
              <path
                d="M 488 195 L 578 195"
                fill="none"
                stroke="var(--border)"
                strokeWidth="3.5"
              />
              <path
                d="M 488 195 L 578 195"
                fill="none"
                stroke="var(--quantum)"
                strokeWidth="2.5"
                className="pipeline-flow-line"
              />

              {/* Features -> Q-Hardware (Amber-warning) */}
              <path
                d="M 488 215 C 535 215, 520 315, 578 315"
                fill="none"
                stroke="var(--border)"
                strokeWidth="3.5"
              />
              <path
                d="M 488 215 C 535 215, 520 315, 578 315"
                fill="none"
                stroke="var(--warning)"
                strokeWidth="2.5"
                className="pipeline-flow-line-slow"
              />

              {/* Merge -> Ledger (Emerald-success) */}
              <path
                d="M 808 75 C 865 75, 850 175, 902 175"
                fill="none"
                stroke="var(--border)"
                strokeWidth="3.5"
              />
              <path
                d="M 808 75 C 865 75, 850 175, 902 175"
                fill="none"
                stroke="var(--classical)"
                strokeWidth="2.5"
                className="pipeline-flow-line"
              />

              <path
                d="M 808 195 L 902 195"
                fill="none"
                stroke="var(--border)"
                strokeWidth="3.5"
              />
              <path
                d="M 808 195 L 902 195"
                fill="none"
                stroke="var(--quantum)"
                strokeWidth="2.5"
                className="pipeline-flow-line"
              />

              <path
                d="M 808 315 C 865 315, 850 215, 902 215"
                fill="none"
                stroke="var(--border)"
                strokeWidth="3.5"
              />
              <path
                d="M 808 315 C 865 315, 850 215, 902 215"
                fill="none"
                stroke="var(--warning)"
                strokeWidth="2.5"
                className="pipeline-flow-line-slow"
              />

              {/* Color-Matched Traveling Signal Dots */}
              {playing && (
                <>
                  <circle r="5" fill="var(--primary)">
                    <animateMotion
                      dur="2s"
                      repeatCount="indefinite"
                      path="M 218 195 L 288 195"
                    />
                  </circle>
                  <circle r="5" fill="var(--classical)">
                    <animateMotion
                      dur="2.4s"
                      begin="0.3s"
                      repeatCount="indefinite"
                      path="M 488 175 C 535 175, 520 75, 578 75"
                    />
                  </circle>
                  <circle r="5" fill="var(--quantum)">
                    <animateMotion
                      dur="2.2s"
                      begin="0.6s"
                      repeatCount="indefinite"
                      path="M 488 195 L 578 195"
                    />
                  </circle>
                  <circle r="5" fill="var(--warning)">
                    <animateMotion
                      dur="3.4s"
                      begin="0.9s"
                      repeatCount="indefinite"
                      path="M 488 215 C 535 215, 520 315, 578 315"
                    />
                  </circle>
                  <circle r="5" fill="var(--classical)">
                    <animateMotion
                      dur="2.4s"
                      begin="1.1s"
                      repeatCount="indefinite"
                      path="M 808 75 C 865 75, 850 175, 902 175"
                    />
                  </circle>
                  <circle r="5" fill="var(--quantum)">
                    <animateMotion
                      dur="2.2s"
                      begin="1.3s"
                      repeatCount="indefinite"
                      path="M 808 195 L 902 195"
                    />
                  </circle>
                  <circle r="5" fill="var(--warning)">
                    <animateMotion
                      dur="3.4s"
                      begin="1.6s"
                      repeatCount="indefinite"
                      path="M 808 315 C 865 315, 850 215, 902 215"
                    />
                  </circle>
                </>
              )}

              {/* Stage 01 — Primary Teal */}
              <g
                role="button"
                tabIndex={0}
                onMouseEnter={() => setHoveredStageId("input")}
                onMouseLeave={() => setHoveredStageId(null)}
                onFocus={() => setHoveredStageId("input")}
                onBlur={() => setHoveredStageId(null)}
                onClick={() => focusStageDetail("input")}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault()
                    focusStageDetail("input")
                  }
                }}
                className="cursor-pointer outline-none"
              >
                <rect
                  x="18"
                  y="128"
                  width="200"
                  height="134"
                  rx="14"
                  fill="var(--card)"
                  stroke="var(--primary)"
                  strokeWidth={isHighlighted("input") ? "3" : "1.75"}
                />
                <rect
                  x="18"
                  y="128"
                  width="200"
                  height="6"
                  rx="3"
                  fill="var(--primary)"
                />
                <circle
                  cx="42"
                  cy="158"
                  r="6"
                  fill="var(--primary)"
                  className={
                    isHighlighted("input") ? "pipeline-pulse" : undefined
                  }
                />
                <text
                  x="56"
                  y="162"
                  fill="var(--primary)"
                  fontSize="11"
                  fontWeight="700"
                >
                  STAGE 01 · DATA
                </text>
                <text
                  x="36"
                  y="191"
                  fill="var(--foreground)"
                  fontSize="15"
                  fontWeight="600"
                >
                  ClinVar HBB Variant
                </text>
                <text
                  x="36"
                  y="214"
                  fill="var(--muted-foreground)"
                  fontSize="12"
                >
                  chr11 coordinates &amp; length
                </text>
                <text
                  x="36"
                  y="232"
                  fill="var(--muted-foreground)"
                  fontSize="12"
                >
                  variant type &amp; consequences
                </text>
              </g>

              {/* Stage 02 — Primary Teal */}
              <g
                role="button"
                tabIndex={0}
                onMouseEnter={() => setHoveredStageId("features")}
                onMouseLeave={() => setHoveredStageId(null)}
                onFocus={() => setHoveredStageId("features")}
                onBlur={() => setHoveredStageId(null)}
                onClick={() => focusStageDetail("features")}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault()
                    focusStageDetail("features")
                  }
                }}
                className="cursor-pointer outline-none"
              >
                <rect
                  x="288"
                  y="120"
                  width="200"
                  height="150"
                  rx="14"
                  fill="var(--card)"
                  stroke="var(--primary)"
                  strokeWidth={isHighlighted("features") ? "3" : "1.75"}
                />
                <rect
                  x="288"
                  y="120"
                  width="200"
                  height="6"
                  rx="3"
                  fill="var(--primary)"
                />
                <circle
                  cx="312"
                  cy="150"
                  r="6"
                  fill="var(--primary)"
                  className={
                    isHighlighted("features") ? "pipeline-pulse" : undefined
                  }
                />
                <text
                  x="326"
                  y="154"
                  fill="var(--primary)"
                  fontSize="11"
                  fontWeight="700"
                >
                  STAGE 02 · ENCODE
                </text>
                <text
                  x="306"
                  y="183"
                  fill="var(--foreground)"
                  fontSize="15"
                  fontWeight="600"
                >
                  Feature Engineering
                </text>
                <text
                  x="306"
                  y="206"
                  fill="var(--muted-foreground)"
                  fontSize="12"
                >
                  log1p(length) + one-hot
                </text>
                <text
                  x="306"
                  y="224"
                  fill="var(--muted-foreground)"
                  fontSize="12"
                >
                  StandardScaler → PCA (6)
                </text>
                <text
                  x="306"
                  y="248"
                  fill="var(--primary)"
                  fontSize="11.5"
                  fontWeight="600"
                  fontFamily="monospace"
                >
                  θ ∈ [0, 1.2]
                </text>
              </g>

              {/* Stage 03A — Classical Slate-Blue */}
              <g
                role="button"
                tabIndex={0}
                onMouseEnter={() => setHoveredStageId("classical")}
                onMouseLeave={() => setHoveredStageId(null)}
                onFocus={() => setHoveredStageId("classical")}
                onBlur={() => setHoveredStageId(null)}
                onClick={() => focusStageDetail("classical")}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault()
                    focusStageDetail("classical")
                  }
                }}
                className="cursor-pointer outline-none"
              >
                <rect
                  x="578"
                  y="24"
                  width="230"
                  height="102"
                  rx="14"
                  fill="var(--card)"
                  stroke="var(--classical)"
                  strokeWidth={isHighlighted("classical") ? "3" : "1.75"}
                />
                <rect
                  x="578"
                  y="24"
                  width="230"
                  height="6"
                  rx="3"
                  fill="var(--classical)"
                />
                <circle
                  cx="602"
                  cy="54"
                  r="5.5"
                  fill="var(--classical)"
                  className={
                    isHighlighted("classical") ? "pipeline-pulse" : undefined
                  }
                />
                <text
                  x="615"
                  y="58"
                  fill="var(--classical)"
                  fontSize="11"
                  fontWeight="700"
                >
                  MODE 03A · CLASSICAL
                </text>
                <text
                  x="596"
                  y="84"
                  fill="var(--foreground)"
                  fontSize="14.5"
                  fontWeight="600"
                >
                  LogReg / RF / RBF SVM
                </text>
                <text
                  x="596"
                  y="107"
                  fill="var(--muted-foreground)"
                  fontSize="12"
                >
                  Instant CPU baseline inference
                </text>
              </g>

              {/* Stage 03B — Quantum Cobalt-Violet */}
              <g
                role="button"
                tabIndex={0}
                onMouseEnter={() => setHoveredStageId("sim")}
                onMouseLeave={() => setHoveredStageId(null)}
                onFocus={() => setHoveredStageId("sim")}
                onBlur={() => setHoveredStageId(null)}
                onClick={() => focusStageDetail("sim")}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault()
                    focusStageDetail("sim")
                  }
                }}
                className="cursor-pointer outline-none"
              >
                <rect
                  x="578"
                  y="144"
                  width="230"
                  height="102"
                  rx="14"
                  fill="var(--card)"
                  stroke="var(--quantum)"
                  strokeWidth={isHighlighted("sim") ? "3" : "1.75"}
                />
                <rect
                  x="578"
                  y="144"
                  width="230"
                  height="6"
                  rx="3"
                  fill="var(--quantum)"
                />
                <circle
                  cx="602"
                  cy="174"
                  r="5.5"
                  fill="var(--quantum)"
                  className={
                    isHighlighted("sim") ? "pipeline-pulse" : undefined
                  }
                />
                <text
                  x="615"
                  y="178"
                  fill="var(--quantum)"
                  fontSize="11"
                  fontWeight="700"
                >
                  MODE 03B · SIMULATOR
                </text>
                <text
                  x="596"
                  y="204"
                  fill="var(--foreground)"
                  fontSize="14.5"
                  fontWeight="600"
                >
                  6-Qubit Statevector QSVC
                </text>
                <text
                  x="596"
                  y="227"
                  fill="var(--muted-foreground)"
                  fontSize="12"
                >
                  ZZFeatureMap · exact fidelity
                </text>
              </g>

              {/* Stage 03C — Hardware Amber */}
              <g
                role="button"
                tabIndex={0}
                onMouseEnter={() => setHoveredStageId("hardware")}
                onMouseLeave={() => setHoveredStageId(null)}
                onFocus={() => setHoveredStageId("hardware")}
                onBlur={() => setHoveredStageId(null)}
                onClick={() => focusStageDetail("hardware")}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault()
                    focusStageDetail("hardware")
                  }
                }}
                className="cursor-pointer outline-none"
              >
                <rect
                  x="578"
                  y="264"
                  width="230"
                  height="102"
                  rx="14"
                  fill="var(--card)"
                  stroke="var(--warning)"
                  strokeWidth={isHighlighted("hardware") ? "3" : "1.75"}
                />
                <rect
                  x="578"
                  y="264"
                  width="230"
                  height="6"
                  rx="3"
                  fill="var(--warning)"
                />
                <circle
                  cx="602"
                  cy="294"
                  r="5.5"
                  fill="var(--warning)"
                  className={
                    isHighlighted("hardware") ? "pipeline-pulse" : undefined
                  }
                />
                <text
                  x="615"
                  y="298"
                  fill="var(--warning)"
                  fontSize="11"
                  fontWeight="700"
                >
                  MODE 03C · HARDWARE
                </text>
                <text
                  x="596"
                  y="324"
                  fill="var(--foreground)"
                  fontSize="14.5"
                  fontWeight="600"
                >
                  IBM Quantum SamplerV2
                </text>
                <text
                  x="596"
                  y="347"
                  fill="var(--muted-foreground)"
                  fontSize="12"
                >
                  ZZ(x)·ZZ†(xᵢ) · RU-guarded job
                </text>
              </g>

              {/* Stage 04 — Ledger Emerald */}
              <g
                role="button"
                tabIndex={0}
                onMouseEnter={() => setHoveredStageId("ledger")}
                onMouseLeave={() => setHoveredStageId(null)}
                onFocus={() => setHoveredStageId("ledger")}
                onBlur={() => setHoveredStageId(null)}
                onClick={() => focusStageDetail("ledger")}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault()
                    focusStageDetail("ledger")
                  }
                }}
                className="cursor-pointer outline-none"
              >
                <rect
                  x="902"
                  y="120"
                  width="200"
                  height="150"
                  rx="14"
                  fill="var(--card)"
                  stroke="var(--success)"
                  strokeWidth={isHighlighted("ledger") ? "3" : "1.75"}
                />
                <rect
                  x="902"
                  y="120"
                  width="200"
                  height="6"
                  rx="3"
                  fill="var(--success)"
                />
                <circle
                  cx="926"
                  cy="150"
                  r="6"
                  fill="var(--success)"
                  className={
                    isHighlighted("ledger") ? "pipeline-pulse" : undefined
                  }
                />
                <text
                  x="940"
                  y="154"
                  fill="var(--success)"
                  fontSize="11"
                  fontWeight="700"
                >
                  STAGE 04 · LEDGER
                </text>
                <text
                  x="920"
                  y="183"
                  fill="var(--foreground)"
                  fontSize="15"
                  fontWeight="600"
                >
                  Results &amp; RU History
                </text>
                <text
                  x="920"
                  y="206"
                  fill="var(--muted-foreground)"
                  fontSize="12"
                >
                  classification_runs
                </text>
                <text
                  x="920"
                  y="224"
                  fill="var(--muted-foreground)"
                  fontSize="12"
                >
                  quantum_jobs &amp; RU
                </text>
              </g>
            </svg>
          </div>

          {/* Brief Hover Tip Bar */}
          <div
            role="status"
            aria-live="polite"
            className="flex min-h-11 items-center gap-2.5 rounded-lg border bg-card px-4 py-2 text-xs text-muted-foreground"
          >
            {hoveredStage ? (
              <>
                <Badge variant={TONE_BADGE_VARIANT[hoveredStage.tone]}>
                  {hoveredStage.step}
                </Badge>
                <span className="font-semibold text-foreground">
                  {hoveredStage.title}:
                </span>
                <span>{hoveredStage.tip}</span>
              </>
            ) : (
              <span>
                Tip: hover over any box in the diagram above for a quick summary
                of that step.
              </span>
            )}
          </div>
        </CardContent>
      </Card>

      {/* Detailed Step-by-Step Guide Below */}
      <section className="flex flex-col gap-4">
        <div className="flex flex-col gap-1">
          <h2 className="text-xl font-semibold tracking-tight">
            Step-by-Step Walkthrough
          </h2>
          <p className="text-sm text-muted-foreground">
            How a single HBB variant moves from raw genomic input to stored
            classification results.
          </p>
        </div>

        <div className="flex flex-col gap-4">
          {PIPELINE_STAGES.map((stage) => {
            const active = selectedStageId === stage.id
            return (
              <Card
                key={stage.id}
                id={`stage-detail-${stage.id}`}
                className={cn(
                  TONE_LEFT_BORDER[stage.tone],
                  "transition-shadow",
                  active && TONE_RING_CLASS[stage.tone]
                )}
                style={{
                  borderLeftColor: TONE_COLOR_VAR[stage.tone],
                }}
              >
                <CardHeader>
                  <div className="flex flex-wrap items-center gap-2.5">
                    <Badge variant={TONE_BADGE_VARIANT[stage.tone]}>
                      Step {stage.step}
                    </Badge>
                    <CardTitle>{stage.title}</CardTitle>
                    <span className="text-xs text-muted-foreground">
                      · {stage.subtitle}
                    </span>
                  </div>
                </CardHeader>
                <CardContent className="flex flex-col gap-3">
                  <p className="text-sm leading-relaxed text-muted-foreground">
                    {stage.detail}
                  </p>
                  <Separator />
                  <ul className="grid gap-2 text-xs text-muted-foreground sm:grid-cols-3">
                    {stage.highlights.map((item) => (
                      <li
                        key={item}
                        className="rounded-md border bg-muted/40 px-3 py-2"
                      >
                        {item}
                      </li>
                    ))}
                  </ul>
                </CardContent>
              </Card>
            )
          })}
        </div>
      </section>

      {/* Closing CTA */}
      <Card className="border-primary/25 bg-primary/5">
        <CardHeader>
          <CardTitle>Ready to try it live?</CardTitle>
          <CardDescription>
            Load a pre-verified real ClinVar HBB variant or enter your own
            coordinates in the Live Test tab.
          </CardDescription>
        </CardHeader>
        <CardFooter className="bg-transparent">
          <Button type="button" onClick={() => onNavigate("test")}>
            Open Live Test
            <ArrowRightIcon data-icon="inline-end" />
          </Button>
        </CardFooter>
      </Card>
    </div>
  )
}
