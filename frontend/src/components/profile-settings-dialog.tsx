import { useState, type FormEvent } from "react"
import {
  AlertCircleIcon,
  CheckCircle2Icon,
  EyeIcon,
  EyeOffIcon,
  KeyRoundIcon,
  ShieldCheckIcon,
  Trash2Icon,
  UserIcon,
} from "lucide-react"

import {
  ApiError,
  deleteQuantumCredentials,
  saveQuantumCredentials,
  updateProfile,
  verifyQuantumCredentials,
  type AuthUser,
  type QuantumConnectionCheck,
  type QuantumCredentialsStatus,
  type RuSummary,
} from "@/lib/api"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import {
  Field,
  FieldDescription,
  FieldGroup,
  FieldLabel,
} from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import {
  InputGroup,
  InputGroupAddon,
  InputGroupButton,
  InputGroupInput,
} from "@/components/ui/input-group"
import { Spinner } from "@/components/ui/spinner"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"

export type SettingsTab = "profile" | "quantum"

interface ProfileSettingsDialogProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  defaultTab: SettingsTab
  user: AuthUser
  onUserChange: (next: AuthUser) => void
  ruSummary: RuSummary | null
  credentials: QuantumCredentialsStatus | null
  encryptionConfigured: boolean
  onCredentialsChange: (next: QuantumCredentialsStatus) => void
}

export function ProfileSettingsDialog({
  open,
  onOpenChange,
  defaultTab,
  user,
  onUserChange,
  ruSummary,
  credentials,
  encryptionConfigured,
  onCredentialsChange,
}: ProfileSettingsDialogProps) {
  const [activeTab, setActiveTab] = useState<SettingsTab>(defaultTab)

  // Profile form state
  const [fullName, setFullName] = useState(user.name)
  const [savingProfile, setSavingProfile] = useState(false)
  const [profileError, setProfileError] = useState<string | null>(null)
  const [profileNotice, setProfileNotice] = useState<string | null>(null)

  // Quantum env form state
  const [apiKey, setApiKey] = useState("")
  const [instanceCrn, setInstanceCrn] = useState("")
  const [preferredBackend, setPreferredBackend] = useState(
    credentials?.preferred_backend ?? "ibm_fez"
  )
  const [maxRuCap, setMaxRuCap] = useState(
    String(credentials?.max_ru_cap ?? 1.0)
  )
  const [showApiKey, setShowApiKey] = useState(false)
  const [showCrn, setShowCrn] = useState(false)

  const [savingCreds, setSavingCreds] = useState(false)
  const [verifying, setVerifying] = useState(false)
  const [removing, setRemoving] = useState(false)
  const [credsError, setCredsError] = useState<string | null>(null)
  const [credsNotice, setCredsNotice] = useState<string | null>(null)
  const [checkResult, setCheckResult] = useState<QuantumConnectionCheck | null>(
    null
  )

  async function handleSaveProfile(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setProfileError(null)
    setProfileNotice(null)

    const trimmed = fullName.trim()
    if (!trimmed) {
      setProfileError("Please enter your full name.")
      return
    }

    setSavingProfile(true)
    try {
      const updated = await updateProfile(trimmed)
      onUserChange({ ...user, name: updated.full_name })
      setProfileNotice("Profile updated.")
    } catch (err) {
      setProfileError(
        err instanceof ApiError ? err.message : "Could not update profile."
      )
    } finally {
      setSavingProfile(false)
    }
  }

  async function handleSaveCredentials(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setCredsError(null)
    setCredsNotice(null)
    setCheckResult(null)

    const parsedCap = Number(maxRuCap)
    if (!Number.isFinite(parsedCap) || parsedCap <= 0 || parsedCap > 100) {
      setCredsError("Per-job RU cap must be between 0.01 and 100.")
      return
    }

    if (!credentials?.configured && (!apiKey.trim() || !instanceCrn.trim())) {
      setCredsError(
        "Enter both your IBM Quantum API key and instance CRN for initial setup."
      )
      return
    }

    setSavingCreds(true)
    try {
      const updated = await saveQuantumCredentials({
        api_key: apiKey.trim() || undefined,
        instance_crn: instanceCrn.trim() || undefined,
        preferred_backend: preferredBackend.trim() || "ibm_fez",
        max_ru_cap: parsedCap,
      })
      onCredentialsChange(updated)
      setApiKey("")
      setInstanceCrn("")
      setCredsNotice("Quantum env variables encrypted and saved on the backend.")
    } catch (err) {
      setCredsError(
        err instanceof ApiError
          ? err.message
          : "Could not save quantum credentials."
      )
    } finally {
      setSavingCreds(false)
    }
  }

  async function handleVerify() {
    setCredsError(null)
    setCredsNotice(null)
    setCheckResult(null)
    setVerifying(true)
    try {
      const result = await verifyQuantumCredentials()
      setCheckResult(result)
      setCredsNotice(
        result.ready
          ? `Connected to ${result.backend_name} (${result.num_qubits} qubits, operational).`
          : `Connected to ${result.backend_name}, but backend is not currently ready.`
      )
      if (credentials) {
        onCredentialsChange({
          ...credentials,
          last_verified_at: new Date().toISOString(),
        })
      }
    } catch (err) {
      setCredsError(
        err instanceof ApiError
          ? err.message
          : "Could not verify IBM Quantum connection."
      )
    } finally {
      setVerifying(false)
    }
  }

  async function handleRemove() {
    setCredsError(null)
    setCredsNotice(null)
    setCheckResult(null)
    setRemoving(true)
    try {
      await deleteQuantumCredentials()
      onCredentialsChange({
        configured: false,
        provider: "ibm_quantum_platform",
        key_hint: null,
        preferred_backend: "ibm_fez",
        max_ru_cap: 1.0,
        is_active: false,
        last_verified_at: null,
        updated_at: null,
      })
      setCredsNotice("Saved quantum credentials deleted.")
    } catch (err) {
      setCredsError(
        err instanceof ApiError
          ? err.message
          : "Could not remove quantum credentials."
      )
    } finally {
      setRemoving(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="w-[92vw] max-w-xl sm:max-w-xl max-h-[88vh] overflow-y-auto p-6">
        <DialogHeader>
          <DialogTitle>Account &amp; Quantum Settings</DialogTitle>
          <DialogDescription>
            Update your profile details or manage encrypted IBM Quantum Cloud
            connection variables stored server-side.
          </DialogDescription>
        </DialogHeader>

        <Tabs
          value={activeTab}
          onValueChange={(value) =>
            setActiveTab(value === "quantum" ? "quantum" : "profile")
          }
          className="w-full"
        >
          <TabsList className="grid w-full grid-cols-2">
            <TabsTrigger value="profile">
              <UserIcon data-icon="inline-start" />
              Profile
            </TabsTrigger>
            <TabsTrigger value="quantum">
              <KeyRoundIcon data-icon="inline-start" />
              Quantum Env
            </TabsTrigger>
          </TabsList>

          {/* Profile Tab */}
          <TabsContent value="profile" className="flex flex-col gap-5 pt-4">
            {profileError && (
              <Alert variant="destructive">
                <AlertCircleIcon />
                <AlertTitle>Update failed</AlertTitle>
                <AlertDescription>{profileError}</AlertDescription>
              </Alert>
            )}

            {profileNotice && (
              <Alert variant="success">
                <CheckCircle2Icon />
                <AlertTitle>Saved</AlertTitle>
                <AlertDescription>{profileNotice}</AlertDescription>
              </Alert>
            )}

            <form
              onSubmit={handleSaveProfile}
              className="flex flex-col gap-5"
              noValidate
            >
              <FieldGroup>
                <Field>
                  <FieldLabel htmlFor="settings-full-name">Full name</FieldLabel>
                  <Input
                    id="settings-full-name"
                    name="full_name"
                    value={fullName}
                    onChange={(e) => setFullName(e.target.value)}
                    maxLength={120}
                    required
                  />
                </Field>

                <Field data-disabled>
                  <FieldLabel htmlFor="settings-email">Email</FieldLabel>
                  <Input
                    id="settings-email"
                    value={user.email}
                    disabled
                    readOnly
                  />
                  <FieldDescription>
                    Signed in via Supabase Auth (managed by the backend).
                  </FieldDescription>
                </Field>
              </FieldGroup>

              <div className="grid gap-3 sm:grid-cols-2">
                <div className="rounded-lg border bg-muted/30 p-3">
                  <p className="text-xs text-muted-foreground">
                    Default RU budget
                  </p>
                  <p className="mt-1 text-lg font-semibold tabular-nums">
                    {(ruSummary?.ru_budget ?? 10).toFixed(4)} RU
                  </p>
                </div>
                <div className="rounded-lg border bg-muted/30 p-3">
                  <p className="text-xs text-muted-foreground">Remaining RU</p>
                  <p className="mt-1 text-lg font-semibold tabular-nums">
                    {(ruSummary?.ru_remaining ?? 10).toFixed(4)} RU
                  </p>
                </div>
              </div>

              <Button type="submit" disabled={savingProfile}>
                {savingProfile && <Spinner data-icon="inline-start" />}
                {savingProfile ? "Saving..." : "Save profile"}
              </Button>
            </form>
          </TabsContent>

          {/* Quantum Env Tab */}
          <TabsContent value="quantum" className="flex flex-col gap-4 pt-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-xs text-muted-foreground">
                Provider: ibm_quantum_platform
              </span>
              <Badge
                variant={credentials?.configured ? "success" : "warning"}
              >
                <ShieldCheckIcon data-icon="inline-start" />
                {credentials?.configured
                  ? `Saved (${credentials.key_hint ?? "encrypted"})`
                  : "Not configured"}
              </Badge>
            </div>

            {!encryptionConfigured && (
              <Alert variant="destructive">
                <AlertCircleIcon />
                <AlertTitle>Server encryption key missing</AlertTitle>
                <AlertDescription>
                  Set CREDENTIALS_ENCRYPTION_KEY in backend/.env before saving
                  quantum credentials.
                </AlertDescription>
              </Alert>
            )}

            {credsError && (
              <Alert variant="destructive">
                <AlertCircleIcon />
                <AlertTitle>Action failed</AlertTitle>
                <AlertDescription>{credsError}</AlertDescription>
              </Alert>
            )}

            {credsNotice && (
              <Alert variant="success">
                <CheckCircle2Icon />
                <AlertTitle>Updated</AlertTitle>
                <AlertDescription>
                  {credsNotice}
                  {checkResult && (
                    <span className="mt-1 block text-xs text-muted-foreground tabular-nums">
                      Queue depth: {checkResult.pending_jobs} · Max circuits/job:{" "}
                      {checkResult.max_experiments}
                    </span>
                  )}
                </AlertDescription>
              </Alert>
            )}

            <form
              onSubmit={handleSaveCredentials}
              className="flex flex-col gap-5"
              noValidate
            >
              <FieldGroup>
                <Field>
                  <FieldLabel htmlFor="dialog-ibm-api-key">
                    IBM Quantum API Key
                  </FieldLabel>
                  <FieldDescription>
                    {credentials?.configured
                      ? `Encrypted value saved (${credentials.key_hint ?? "stored"}). Leave blank to keep it.`
                      : "Your ibm_quantum_platform API token."}
                  </FieldDescription>
                  <InputGroup>
                    <InputGroupInput
                      id="dialog-ibm-api-key"
                      name="ibm_api_key"
                      type={showApiKey ? "text" : "password"}
                      autoComplete="off"
                      placeholder={
                        credentials?.configured
                          ? "Leave blank to keep existing key"
                          : "Enter IBM Quantum API key"
                      }
                      value={apiKey}
                      onChange={(e) => setApiKey(e.target.value)}
                    />
                    <InputGroupAddon align="inline-end">
                      <InputGroupButton
                        size="icon-xs"
                        aria-label={showApiKey ? "Hide API key" : "Show API key"}
                        aria-pressed={showApiKey}
                        onClick={() => setShowApiKey((v) => !v)}
                      >
                        {showApiKey ? <EyeOffIcon /> : <EyeIcon />}
                      </InputGroupButton>
                    </InputGroupAddon>
                  </InputGroup>
                </Field>

                <Field>
                  <FieldLabel htmlFor="dialog-ibm-crn">
                    IBM Quantum Instance CRN
                  </FieldLabel>
                  <FieldDescription>
                    {credentials?.configured
                      ? "Encrypted CRN saved. Leave blank to keep it."
                      : "Required alongside your API key."}
                  </FieldDescription>
                  <InputGroup>
                    <InputGroupInput
                      id="dialog-ibm-crn"
                      name="ibm_crn"
                      type={showCrn ? "text" : "password"}
                      autoComplete="off"
                      placeholder={
                        credentials?.configured
                          ? "Leave blank to keep existing CRN"
                          : "crn:v1:bluemix:public:quantum-computing:..."
                      }
                      value={instanceCrn}
                      onChange={(e) => setInstanceCrn(e.target.value)}
                    />
                    <InputGroupAddon align="inline-end">
                      <InputGroupButton
                        size="icon-xs"
                        aria-label={showCrn ? "Hide CRN" : "Show CRN"}
                        aria-pressed={showCrn}
                        onClick={() => setShowCrn((v) => !v)}
                      >
                        {showCrn ? <EyeOffIcon /> : <EyeIcon />}
                      </InputGroupButton>
                    </InputGroupAddon>
                  </InputGroup>
                </Field>

                <div className="grid gap-4 sm:grid-cols-2">
                  <Field>
                    <FieldLabel htmlFor="dialog-preferred-backend">
                      Preferred backend
                    </FieldLabel>
                    <Input
                      id="dialog-preferred-backend"
                      value={preferredBackend}
                      onChange={(e) => setPreferredBackend(e.target.value)}
                      placeholder="ibm_fez"
                    />
                  </Field>

                  <Field>
                    <FieldLabel htmlFor="dialog-max-ru-cap">
                      Per-job RU safety cap
                    </FieldLabel>
                    <Input
                      id="dialog-max-ru-cap"
                      type="number"
                      min="0.01"
                      max="100"
                      step="0.05"
                      value={maxRuCap}
                      onChange={(e) => setMaxRuCap(e.target.value)}
                    />
                  </Field>
                </div>
              </FieldGroup>

              <div className="flex flex-wrap gap-2">
                <Button type="submit" disabled={savingCreds}>
                  {savingCreds ? (
                    <Spinner data-icon="inline-start" />
                  ) : (
                    <KeyRoundIcon data-icon="inline-start" />
                  )}
                  {savingCreds ? "Saving..." : "Save credentials"}
                </Button>

                {credentials?.configured && (
                  <>
                    <Button
                      type="button"
                      variant="outline"
                      disabled={verifying}
                      onClick={() => void handleVerify()}
                    >
                      {verifying ? (
                        <Spinner data-icon="inline-start" />
                      ) : (
                        <ShieldCheckIcon data-icon="inline-start" />
                      )}
                      {verifying ? "Checking..." : "Verify"}
                    </Button>

                    <Button
                      type="button"
                      variant="destructive"
                      disabled={removing}
                      onClick={() => void handleRemove()}
                    >
                      {removing ? (
                        <Spinner data-icon="inline-start" />
                      ) : (
                        <Trash2Icon data-icon="inline-start" />
                      )}
                      Remove
                    </Button>
                  </>
                )}
              </div>

              <p className="text-xs text-muted-foreground">
                {credentials?.last_verified_at
                  ? `Last verified: ${new Date(credentials.last_verified_at).toLocaleString()}`
                  : "Never stored in the browser — Fernet-encrypted in Supabase."}
              </p>
            </form>
          </TabsContent>
        </Tabs>
      </DialogContent>
    </Dialog>
  )
}
