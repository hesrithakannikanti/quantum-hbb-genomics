import { useEffect, useRef, useState, type CSSProperties } from "react"
import { RotateCcwIcon, SparklesIcon } from "lucide-react"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { cn } from "cn"

type ResultTone = "classical" | "quantum" | "warning"

interface BenchmarkResult {
  id: string
  index: string
  badgeLabel: string
  badgeVariant: ResultTone
  title: string
  backend: string
  evalSet: string
  accuracy: number
  secondaryLabel: string
  peak?: boolean
  colorVar: string
  metaNote?: string
  metrics: { label: string; value: string }[]
}

const BENCHMARK_RESULTS: BenchmarkResult[] = [
  {
    id: "classical-rf",
    index: "01",
    badgeLabel: "01 · Classical",
    badgeVariant: "classical",
    title: "Classical Random Forest (27 features)",
    backend: "CPU (scikit-learn)",
    evalSet: "273 held-out",
    accuracy: 95.6,
    secondaryLabel: "0.956",
    colorVar: "var(--classical)",
    metaNote: "Deterministic CPU ensemble · full 27 features",
    metrics: [
      { label: "Precision", value: "0.949" },
      { label: "Recall", value: "0.931" },
      { label: "F1", value: "0.940" },
      { label: "ROC-AUC", value: "0.986" },
    ],
  },
  {
    id: "quantum-sim",
    index: "02",
    badgeLabel: "02 · Simulator",
    badgeVariant: "quantum",
    title: "Quantum QSVC (8 qubits, ZZFeatureMap)",
    backend: "Ideal statevector simulator",
    evalSet: "273 held-out",
    accuracy: 96.34,
    secondaryLabel: "0.963",
    peak: true,
    colorVar: "var(--quantum)",
    metaNote: "Noiseless statevector kernel · 164 support vectors",
    metrics: [
      { label: "Precision", value: "0.950" },
      { label: "Recall", value: "0.950" },
      { label: "F1", value: "0.950" },
      { label: "ROC-AUC", value: "0.981" },
    ],
  },
  {
    id: "quantum-ibm",
    index: "03",
    badgeLabel: "03 · IBM QPU",
    badgeVariant: "warning",
    title: "Quantum QSVC (8 qubits, inference on QPU)",
    backend: "IBM ibm_fez",
    evalSet: "48-variant subset",
    accuracy: 68.75,
    secondaryLabel: "33 / 48",
    colorVar: "var(--warning)",
    metaNote: "27 jobs · 7,872 circuits · 64 shots · 3.401496 RUs",
    metrics: [
      { label: "Precision", value: "0.545" },
      { label: "Recall", value: "1.000" },
      { label: "F1", value: "0.706" },
      { label: "ROC-AUC", value: "—" },
    ],
  },
]

const DURATION_MS = 1450
const STAGGER_MS = 110

function easeOutCubic(t: number): number {
  return 1 - Math.pow(1 - t, 3)
}

function prefersReducedMotion(): boolean {
  if (typeof window === "undefined" || !window.matchMedia) return false
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches
}

function formatPct(value: number): string {
  return `${value.toFixed(2)}%`
}

export function AccuracyShowcase() {
  const sectionRef = useRef<HTMLElement | null>(null)
  const hasTriggeredRef = useRef(false)
  const [runKey, setRunKey] = useState(0)
  const [values, setValues] = useState<number[]>(() =>
    prefersReducedMotion()
      ? BENCHMARK_RESULTS.map((item) => item.accuracy)
      : BENCHMARK_RESULTS.map(() => 0)
  )

  useEffect(() => {
    const targets = BENCHMARK_RESULTS.map((item) => item.accuracy)
    let rafId = 0
    let observer: IntersectionObserver | null = null

    const startAnimation = () => {
      if (prefersReducedMotion()) {
        setValues(targets)
        return
      }
      const startTime = performance.now()
      const totalDuration =
        DURATION_MS + STAGGER_MS * (BENCHMARK_RESULTS.length - 1)

      const step = (now: number) => {
        const elapsed = now - startTime
        const nextValues = BENCHMARK_RESULTS.map((item, idx) => {
          const localElapsed = elapsed - idx * STAGGER_MS
          if (localElapsed <= 0) return 0
          const progress = Math.min(1, localElapsed / DURATION_MS)
          return item.accuracy * easeOutCubic(progress)
        })
        setValues(nextValues)
        if (elapsed < totalDuration) {
          rafId = window.requestAnimationFrame(step)
        } else {
          setValues(targets)
        }
      }

      rafId = window.requestAnimationFrame(step)
    }

    if (runKey > 0) {
      hasTriggeredRef.current = true
      startAnimation()
      return () => {
        if (rafId) window.cancelAnimationFrame(rafId)
      }
    }

    const node = sectionRef.current
    if (!node || typeof IntersectionObserver === "undefined") {
      rafId = window.requestAnimationFrame(startAnimation)
      return () => {
        if (rafId) window.cancelAnimationFrame(rafId)
      }
    }

    observer = new IntersectionObserver(
      (entries) => {
        if (hasTriggeredRef.current) return
        if (entries.some((entry) => entry.isIntersecting)) {
          hasTriggeredRef.current = true
          observer?.disconnect()
          startAnimation()
        }
      },
      { threshold: 0.2 }
    )
    observer.observe(node)

    return () => {
      observer?.disconnect()
      if (rafId) window.cancelAnimationFrame(rafId)
    }
  }, [runKey])

  return (
    <section
      ref={sectionRef}
      aria-labelledby="accuracy-achieved-heading"
      className="flex flex-col gap-5"
    >
      <div className="flex flex-col gap-2 sm:flex-row sm:items-end sm:justify-between">
        <div className="flex flex-col gap-1">
          <div className="flex flex-wrap items-center gap-2">
            <Badge variant="outline">ClinVar HBB · 8-Qubit Benchmark</Badge>
          </div>
          <h2
            id="accuracy-achieved-heading"
            className="text-xl font-semibold tracking-tight sm:text-2xl"
          >
            Accuracy We Achieved
          </h2>
          <p className="text-sm text-muted-foreground">
            Held-out results across the classical baseline, ideal statevector
            simulator, and real IBM Quantum hardware.
          </p>
        </div>

        <Button
          type="button"
          variant="outline"
          size="sm"
          onClick={() => setRunKey((prev) => prev + 1)}
          className="w-fit shrink-0"
        >
          <RotateCcwIcon data-icon="inline-start" />
          Replay count-up
        </Button>
      </div>

      <div className="grid gap-5 lg:grid-cols-3">
        {BENCHMARK_RESULTS.map((result, idx) => {
          const current = values[idx] ?? 0
          const finalText = formatPct(result.accuracy)
          const ringStyle = {
            "--value": current,
            "--fill-color": result.colorVar,
          } as CSSProperties

          return (
            <Card
              key={result.id}
              className={cn(
                "relative overflow-hidden border-t-4 transition-shadow",
                result.peak &&
                  "shadow-md ring-1 ring-quantum/35 dark:ring-quantum/45"
              )}
              style={{
                borderTopColor: result.colorVar,
                backgroundImage: result.peak
                  ? "radial-gradient(24rem 14rem at 50% 0%, color-mix(in oklch, var(--quantum) 13%, transparent), transparent 72%)"
                  : `radial-gradient(20rem 11rem at 50% 0%, color-mix(in oklch, ${result.colorVar} 8%, transparent), transparent 72%)`,
              }}
            >
              <CardHeader className="gap-2 pb-2">
                <div className="flex items-center justify-between gap-2">
                  <Badge variant={result.badgeVariant}>
                    {result.badgeLabel}
                  </Badge>
                  {result.peak ? (
                    <Badge variant="quantum">
                      <SparklesIcon data-icon="inline-start" />
                      Peak Score
                    </Badge>
                  ) : (
                    <span className="font-mono text-xs text-muted-foreground tabular-nums">
                      {result.evalSet}
                    </span>
                  )}
                </div>
                <CardTitle className="text-base leading-snug">
                  {result.title}
                </CardTitle>
                <p className="text-xs text-muted-foreground">
                  {result.backend}
                  {result.peak ? ` · ${result.evalSet}` : ""}
                </p>
              </CardHeader>

              <CardContent className="flex flex-col items-center gap-5 pt-2">
                {/* Semantic circular progress ring with synchronized 0 -> target% counter */}
                <div className="accuracy-ring-wrapper">
                  <progress
                    value={Number(current.toFixed(2))}
                    max={100}
                    aria-label={`${result.title} accuracy`}
                    aria-valuetext={`${finalText} (${result.secondaryLabel})`}
                    className="accuracy-ring"
                    style={ringStyle}
                  />
                  <div
                    className="accuracy-ring-content flex flex-col items-center justify-center text-center"
                    aria-hidden="true"
                  >
                    <span
                      className="text-3xl font-bold tracking-tight text-foreground tabular-nums sm:text-[2.15rem]"
                      style={{ color: result.colorVar }}
                    >
                      {formatPct(current)}
                    </span>
                    <span className="mt-0.5 font-mono text-xs font-medium text-muted-foreground tabular-nums">
                      {result.secondaryLabel}
                    </span>
                  </div>
                </div>

                {/* Compact supporting metrics */}
                <dl className="grid w-full grid-cols-4 gap-1.5 rounded-lg border bg-muted/35 p-2.5 text-center">
                  {result.metrics.map((metric) => (
                    <div key={metric.label} className="flex flex-col gap-0.5">
                      <dt className="text-[10px] font-medium tracking-wide text-muted-foreground uppercase">
                        {metric.label}
                      </dt>
                      <dd className="font-mono text-xs font-semibold text-foreground tabular-nums sm:text-[13px]">
                        {metric.value}
                      </dd>
                    </div>
                  ))}
                </dl>

                <p className="min-h-4 text-center font-mono text-[11px] text-muted-foreground">
                  {result.metaNote}
                </p>
              </CardContent>
            </Card>
          )
        })}
      </div>

      <p className="text-xs leading-relaxed text-muted-foreground">
        Results from the 8-qubit random-split benchmark (
        <span className="font-mono">ncbi_hbb_comparison.csv</span> and{" "}
        <span className="font-mono">ncbi_classical_vs_ibm_qsvc.csv</span>).
        On IBM <span className="font-mono">ibm_fez</span>, the QSVC model was
        trained locally and test-kernel inference ran across 27 completed jobs
        (7,872 circuits, 64 shots, 3.401496 RUs). Live Test runs the stricter
        grouped-split 6-qubit pipeline.
      </p>
    </section>
  )
}
