import { useEffect, useRef, useState } from "react"

import { AuthCard } from "@/components/auth-card"
import { DashboardView } from "@/components/dashboard-view"
import { LiveTestView } from "@/components/live-test-view"
import {
  ProfileSettingsDialog,
  type SettingsTab,
} from "@/components/profile-settings-dialog"
import { QuantumJobsView } from "@/components/quantum-jobs-view"
import { SiteHeader, type AppPage } from "@/components/site-header"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import {
  Card,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card"
import { Spinner } from "@/components/ui/spinner"
import {
  ApiError,
  getCurrentUser,
  getWorkspaceSummary,
  logoutUser,
  verifyEmail,
  type AuthUser,
  type RuSummary,
  type WorkspaceSummary,
} from "@/lib/api"

export function App() {
  const [user, setUser] = useState<AuthUser | null>(null)
  const [checkingSession, setCheckingSession] = useState(true)
  const [verifyingLink, setVerifyingLink] = useState(false)
  const [bootstrapError, setBootstrapError] = useState<string | null>(null)
  const [activePage, setActivePage] = useState<AppPage>("dashboard")
  const [summary, setSummary] = useState<WorkspaceSummary | null>(null)
  const [ruSummary, setRuSummary] = useState<RuSummary | null>(null)
  const [summaryWarning, setSummaryWarning] = useState<string | null>(null)
  const [signingOut, setSigningOut] = useState(false)
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [settingsTab, setSettingsTab] = useState<SettingsTab>("profile")
  const [settingsKey, setSettingsKey] = useState(0)
  const bootstrapStartedRef = useRef(false)

  useEffect(() => {
    if (bootstrapStartedRef.current) {
      return
    }
    bootstrapStartedRef.current = true

    async function bootstrap() {
      const params = new URLSearchParams(window.location.search)
      const tokenHash = params.get("token_hash")
      const verificationType = params.get("type")

      if (
        tokenHash &&
        (verificationType === "signup" || verificationType === "email")
      ) {
        window.history.replaceState({}, document.title, window.location.pathname)
        setVerifyingLink(true)

        try {
          const verifiedUser = await verifyEmail({
            type: verificationType,
            token_hash: tokenHash,
          })
          setUser(verifiedUser)
          setBootstrapError(null)
          setActivePage("dashboard")
        } catch (error) {
          setBootstrapError(
            error instanceof ApiError
              ? error.message
              : "Email verification link is invalid or expired."
          )
        } finally {
          setVerifyingLink(false)
          setCheckingSession(false)
        }
        return
      }

      try {
        const currentUser = await getCurrentUser()
        setUser(currentUser)
      } catch (error) {
        if (error instanceof ApiError && error.code !== "network_error") {
          setBootstrapError(error.message)
        }
      } finally {
        setCheckingSession(false)
      }
    }

    void bootstrap()
  }, [])

  useEffect(() => {
    let active = true
    if (!user) {
      return () => {
        active = false
      }
    }

    async function load() {
      try {
        const data = await getWorkspaceSummary()
        if (active) {
          setSummary(data)
          setRuSummary(data.ru_summary)
          setSummaryWarning(null)
        }
      } catch (error) {
        if (active && error instanceof ApiError) {
          setSummaryWarning(error.message)
        }
      }
    }

    void load()
    return () => {
      active = false
    }
  }, [user])

  function openSettings(tab: SettingsTab) {
    setSettingsTab(tab)
    setSettingsKey((k) => k + 1)
    setSettingsOpen(true)
  }

  async function handleSignOut() {
    setSigningOut(true)
    try {
      await logoutUser()
    } finally {
      setSigningOut(false)
      setUser(null)
      setSummary(null)
      setRuSummary(null)
      setSummaryWarning(null)
      setSettingsOpen(false)
      setActivePage("dashboard")
      setBootstrapError(null)
    }
  }

  return (
    <div className="flex min-h-svh flex-col bg-background text-foreground">
      <SiteHeader
        authenticated={Boolean(user)}
        activePage={activePage}
        onNavigate={setActivePage}
        onOpenSettings={openSettings}
        ruRemaining={ruSummary?.ru_remaining ?? null}
        userName={user?.name ?? null}
        userEmail={user?.email ?? null}
        onSignOut={user ? () => void handleSignOut() : undefined}
        signingOut={signingOut}
      />

      {checkingSession ? (
        <main className="flex flex-1 items-center justify-center px-4 py-12 sm:px-6">
          <Card className="w-full max-w-md">
            <CardHeader>
              <div className="flex items-center gap-2.5">
                <Spinner />
                <CardTitle>
                  {verifyingLink ? "Verifying email" : "Loading"}
                </CardTitle>
              </div>
              <CardDescription>
                {verifyingLink
                  ? "Confirming your verification link with the backend..."
                  : "Checking your session..."}
              </CardDescription>
            </CardHeader>
          </Card>
        </main>
      ) : !user ? (
        <main className="flex flex-1 items-center justify-center px-4 py-12 sm:px-6">
          <AuthCard
            initialError={bootstrapError}
            onAuthenticated={(authenticatedUser) => {
              setUser(authenticatedUser)
              setActivePage("dashboard")
              setBootstrapError(null)
            }}
          />
        </main>
      ) : (
        <>
          <main className="flex-1">
            {summaryWarning && (
              <div className="mx-auto max-w-7xl px-4 pt-6 sm:px-6">
                <Alert variant="destructive">
                  <AlertTitle>Database setup notice</AlertTitle>
                  <AlertDescription>{summaryWarning}</AlertDescription>
                </Alert>
              </div>
            )}

            {activePage === "dashboard" && (
              <DashboardView
                userName={user.name}
                onNavigate={setActivePage}
              />
            )}

            {activePage === "test" && (
              <LiveTestView
                summary={summary}
                ruSummary={ruSummary}
                onRuSummaryChange={setRuSummary}
                onOpenSettings={openSettings}
              />
            )}

            {activePage === "history" && (
              <QuantumJobsView onRuSummaryChange={setRuSummary} />
            )}
          </main>

          <ProfileSettingsDialog
            key={settingsKey}
            open={settingsOpen}
            onOpenChange={setSettingsOpen}
            defaultTab={settingsTab}
            user={user}
            onUserChange={setUser}
            ruSummary={ruSummary}
            credentials={summary?.credentials ?? null}
            encryptionConfigured={summary?.encryption_configured ?? true}
            onCredentialsChange={(next) => {
              setSummary((prev) =>
                prev ? { ...prev, credentials: next } : prev
              )
            }}
          />
        </>
      )}
    </div>
  )
}

export default App
