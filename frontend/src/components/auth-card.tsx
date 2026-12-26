import { useRef, useState, type FormEvent } from "react"
import {
  AlertCircleIcon,
  ArrowLeftIcon,
  EyeIcon,
  EyeOffIcon,
  MailCheckIcon,
  RefreshCwIcon,
} from "lucide-react"

import {
  ApiError,
  loginUser,
  registerUser,
  resendVerification,
  type AuthUser,
} from "@/lib/api"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import {
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
} from "@/components/ui/card"
import {
  Field,
  FieldDescription,
  FieldError,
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

type AuthMode = "login" | "register"

interface FieldErrors {
  name?: string
  email?: string
  password?: string
}

interface AuthCardProps {
  onAuthenticated: (user: AuthUser) => void
  initialError?: string | null
  initialMode?: AuthMode
}

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/

function validateName(value: string): string | undefined {
  const trimmed = value.trim()
  if (!trimmed) {
    return "Please enter your full name."
  }
  if (trimmed.length > 120) {
    return "Name must be 120 characters or fewer."
  }
  return undefined
}

function validateEmail(value: string): string | undefined {
  const trimmed = value.trim()
  if (!trimmed) {
    return "Please enter your email address."
  }
  if (!EMAIL_PATTERN.test(trimmed)) {
    return "Enter an email address in the format you@example.com."
  }
  return undefined
}

function validatePassword(value: string, isNew: boolean): string | undefined {
  if (!value) {
    return "Please enter your password."
  }
  if (isNew && value.length < 8) {
    return "Password must be at least 8 characters long."
  }
  return undefined
}

export function AuthCard({
  onAuthenticated,
  initialError = null,
  initialMode = "login",
}: AuthCardProps) {
  const [mode, setMode] = useState<AuthMode>(initialMode)
  const [verificationEmail, setVerificationEmail] = useState<string | null>(
    null
  )
  const [verificationNotice, setVerificationNotice] = useState<string | null>(
    null
  )

  // Login form state
  const [loginEmail, setLoginEmail] = useState("")
  const [loginPassword, setLoginPassword] = useState("")
  const [showLoginPassword, setShowLoginPassword] = useState(false)
  const [loginErrors, setLoginErrors] = useState<FieldErrors>({})
  const [loginUnverifiedEmail, setLoginUnverifiedEmail] = useState<
    string | null
  >(null)

  // Register form state
  const [registerName, setRegisterName] = useState("")
  const [registerEmail, setRegisterEmail] = useState("")
  const [registerPassword, setRegisterPassword] = useState("")
  const [showRegisterPassword, setShowRegisterPassword] = useState(false)
  const [registerErrors, setRegisterErrors] = useState<FieldErrors>({})

  // Shared async status state
  const [submitting, setSubmitting] = useState(false)
  const [resending, setResending] = useState(false)
  const [formError, setFormError] = useState<string | null>(initialError)
  const [statusMessage, setStatusMessage] = useState<string | null>(null)

  // Focus refs for moving focus to the first invalid control on submit
  const loginEmailRef = useRef<HTMLInputElement>(null)
  const loginPasswordRef = useRef<HTMLInputElement>(null)
  const registerNameRef = useRef<HTMLInputElement>(null)
  const registerEmailRef = useRef<HTMLInputElement>(null)
  const registerPasswordRef = useRef<HTMLInputElement>(null)

  function handleModeChange(nextValue: string) {
    const nextMode = nextValue === "register" ? "register" : "login"
    setMode(nextMode)
    setFormError(null)
    setStatusMessage(null)
    setLoginUnverifiedEmail(null)
  }

  async function handleLoginSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setFormError(null)
    setStatusMessage(null)
    setLoginUnverifiedEmail(null)

    const errors: FieldErrors = {
      email: validateEmail(loginEmail),
      password: validatePassword(loginPassword, false),
    }
    setLoginErrors(errors)

    if (errors.email) {
      loginEmailRef.current?.focus()
      return
    }
    if (errors.password) {
      loginPasswordRef.current?.focus()
      return
    }

    setSubmitting(true)
    try {
      const user = await loginUser({
        email: loginEmail.trim(),
        password: loginPassword,
      })
      onAuthenticated(user)
    } catch (error) {
      if (error instanceof ApiError) {
        if (error.code === "email_not_confirmed") {
          setLoginUnverifiedEmail(loginEmail.trim())
        }
        setFormError(error.message)
      } else {
        setFormError("Unable to sign in. Please try again.")
      }
    } finally {
      setSubmitting(false)
    }
  }

  async function handleRegisterSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setFormError(null)
    setStatusMessage(null)

    const errors: FieldErrors = {
      name: validateName(registerName),
      email: validateEmail(registerEmail),
      password: validatePassword(registerPassword, true),
    }
    setRegisterErrors(errors)

    if (errors.name) {
      registerNameRef.current?.focus()
      return
    }
    if (errors.email) {
      registerEmailRef.current?.focus()
      return
    }
    if (errors.password) {
      registerPasswordRef.current?.focus()
      return
    }

    setSubmitting(true)
    try {
      const result = await registerUser({
        name: registerName.trim(),
        email: registerEmail.trim(),
        password: registerPassword,
      })

      if (!result.needs_verification && result.user) {
        onAuthenticated(result.user)
        return
      }

      setVerificationEmail(registerEmail.trim())
      setVerificationNotice(result.message)
      setRegisterPassword("")
      setStatusMessage(result.message)
    } catch (error) {
      if (error instanceof ApiError) {
        setFormError(error.message)
      } else {
        setFormError("Unable to create your account. Please try again.")
      }
    } finally {
      setSubmitting(false)
    }
  }

  async function handleResend(targetEmail: string) {
    setFormError(null)
    setStatusMessage(null)
    setResending(true)
    try {
      const message = await resendVerification(targetEmail)
      setVerificationEmail(targetEmail)
      setVerificationNotice(message)
      setStatusMessage(message)
    } catch (error) {
      if (error instanceof ApiError) {
        setFormError(error.message)
      } else {
        setFormError("Could not resend the verification email.")
      }
    } finally {
      setResending(false)
    }
  }

  function handleBackToLogin() {
    setVerificationEmail(null)
    setVerificationNotice(null)
    setFormError(null)
    setStatusMessage(null)
    setMode("login")
  }

  if (verificationEmail) {
    return (
      <Card className="w-full max-w-md">
        <CardHeader>
          <CardTitle id="verify-heading">Verify your email</CardTitle>
          <CardDescription>
            Confirm your address to finish creating your account.
          </CardDescription>
        </CardHeader>

        <CardContent className="flex flex-col gap-5">
          <Alert variant="success">
            <MailCheckIcon />
            <AlertTitle>Check your inbox</AlertTitle>
            <AlertDescription>
              {verificationNotice ??
                `We sent a verification link to ${verificationEmail}. Click the link in that email to verify your account.`}
            </AlertDescription>
          </Alert>

          <p className="text-sm text-muted-foreground">
            Once verified, you will be signed in automatically (or return here
            and sign in with your email and password).
          </p>

          {formError && (
            <Alert variant="destructive">
              <AlertCircleIcon />
              <AlertTitle>Could not resend email</AlertTitle>
              <AlertDescription>{formError}</AlertDescription>
            </Alert>
          )}

          <div className="flex flex-col gap-2">
            <Button
              type="button"
              variant="outline"
              className="w-full"
              disabled={resending}
              onClick={() => handleResend(verificationEmail)}
            >
              {resending ? (
                <Spinner data-icon="inline-start" />
              ) : (
                <RefreshCwIcon data-icon="inline-start" />
              )}
              {resending ? "Sending email..." : "Resend verification email"}
            </Button>

            <Button
              type="button"
              variant="ghost"
              className="w-full"
              onClick={handleBackToLogin}
            >
              <ArrowLeftIcon data-icon="inline-start" />
              Back to sign in
            </Button>
          </div>
        </CardContent>

        <CardFooter>
          <p className="text-xs text-muted-foreground">
            All authentication requests go through the backend server.
          </p>
        </CardFooter>

        <div role="status" aria-live="polite" className="sr-only">
          {statusMessage ?? formError ?? ""}
        </div>
      </Card>
    )
  }

  return (
    <Card className="w-full max-w-md">
      <CardHeader>
        <CardTitle>
          {mode === "login" ? "Sign in" : "Create your account"}
        </CardTitle>
        <CardDescription>
          {mode === "login"
            ? "Access your Quantum HBB Genomics workspace."
            : "Enter your name, email, and a password to register."}
        </CardDescription>
      </CardHeader>

      <CardContent className="flex flex-col gap-5">
        <Tabs value={mode} onValueChange={handleModeChange} className="w-full">
          <TabsList className="grid w-full grid-cols-2">
            <TabsTrigger value="login">Sign in</TabsTrigger>
            <TabsTrigger value="register">Register</TabsTrigger>
          </TabsList>

          {formError && (
            <Alert variant="destructive" className="mt-4">
              <AlertCircleIcon />
              <AlertTitle>
                {loginUnverifiedEmail
                  ? "Email not verified"
                  : mode === "login"
                    ? "Sign in failed"
                    : "Registration failed"}
              </AlertTitle>
              <AlertDescription className="flex flex-col gap-2">
                <span>{formError}</span>
                {loginUnverifiedEmail && (
                  <div>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      disabled={resending}
                      onClick={() => handleResend(loginUnverifiedEmail)}
                    >
                      {resending ? (
                        <Spinner data-icon="inline-start" />
                      ) : (
                        <RefreshCwIcon data-icon="inline-start" />
                      )}
                      {resending
                        ? "Sending..."
                        : "Resend verification email"}
                    </Button>
                  </div>
                )}
              </AlertDescription>
            </Alert>
          )}

          <TabsContent value="login" className="pt-4">
            <form
              method="post"
              noValidate
              aria-label="Sign in form"
              onSubmit={handleLoginSubmit}
              className="flex flex-col gap-5"
            >
              <FieldGroup>
                <Field data-invalid={Boolean(loginErrors.email) || undefined}>
                  <FieldLabel htmlFor="login-email">Email</FieldLabel>
                  <Input
                    ref={loginEmailRef}
                    id="login-email"
                    name="email"
                    type="email"
                    autoComplete="username"
                    spellCheck={false}
                    enterKeyHint="next"
                    placeholder="you@example.com"
                    required
                    aria-invalid={Boolean(loginErrors.email)}
                    aria-describedby={
                      loginErrors.email ? "login-email-error" : undefined
                    }
                    value={loginEmail}
                    onChange={(event) => {
                      setLoginEmail(event.target.value)
                      if (loginErrors.email) {
                        setLoginErrors((prev) => ({
                          ...prev,
                          email: undefined,
                        }))
                      }
                    }}
                    onBlur={() => {
                      if (loginEmail) {
                        setLoginErrors((prev) => ({
                          ...prev,
                          email: validateEmail(loginEmail),
                        }))
                      }
                    }}
                  />
                  <FieldError id="login-email-error">
                    {loginErrors.email}
                  </FieldError>
                </Field>

                <Field
                  data-invalid={Boolean(loginErrors.password) || undefined}
                >
                  <FieldLabel htmlFor="login-password">Password</FieldLabel>
                  <InputGroup>
                    <InputGroupInput
                      ref={loginPasswordRef}
                      id="login-password"
                      name="password"
                      type={showLoginPassword ? "text" : "password"}
                      autoComplete="current-password"
                      enterKeyHint="done"
                      required
                      aria-invalid={Boolean(loginErrors.password)}
                      aria-describedby={
                        loginErrors.password
                          ? "login-password-error"
                          : undefined
                      }
                      value={loginPassword}
                      onChange={(event) => {
                        setLoginPassword(event.target.value)
                        if (loginErrors.password) {
                          setLoginErrors((prev) => ({
                            ...prev,
                            password: undefined,
                          }))
                        }
                      }}
                    />
                    <InputGroupAddon align="inline-end">
                      <InputGroupButton
                        size="icon-xs"
                        aria-label={
                          showLoginPassword ? "Hide password" : "Show password"
                        }
                        aria-pressed={showLoginPassword}
                        onClick={() =>
                          setShowLoginPassword((visible) => !visible)
                        }
                      >
                        {showLoginPassword ? <EyeOffIcon /> : <EyeIcon />}
                      </InputGroupButton>
                    </InputGroupAddon>
                  </InputGroup>
                  <FieldError id="login-password-error">
                    {loginErrors.password}
                  </FieldError>
                </Field>
              </FieldGroup>

              <Button type="submit" className="w-full" disabled={submitting}>
                {submitting && <Spinner data-icon="inline-start" />}
                {submitting ? "Signing in..." : "Sign in"}
              </Button>
            </form>
          </TabsContent>

          <TabsContent value="register" className="pt-4">
            <form
              method="post"
              noValidate
              aria-label="Registration form"
              onSubmit={handleRegisterSubmit}
              className="flex flex-col gap-5"
            >
              <FieldGroup>
                <Field data-invalid={Boolean(registerErrors.name) || undefined}>
                  <FieldLabel htmlFor="register-name">Full name</FieldLabel>
                  <Input
                    ref={registerNameRef}
                    id="register-name"
                    name="name"
                    type="text"
                    autoComplete="name"
                    enterKeyHint="next"
                    placeholder="Ada Lovelace"
                    maxLength={120}
                    required
                    aria-invalid={Boolean(registerErrors.name)}
                    aria-describedby={
                      registerErrors.name ? "register-name-error" : undefined
                    }
                    value={registerName}
                    onChange={(event) => {
                      setRegisterName(event.target.value)
                      if (registerErrors.name) {
                        setRegisterErrors((prev) => ({
                          ...prev,
                          name: undefined,
                        }))
                      }
                    }}
                    onBlur={() => {
                      if (registerName) {
                        setRegisterErrors((prev) => ({
                          ...prev,
                          name: validateName(registerName),
                        }))
                      }
                    }}
                  />
                  <FieldError id="register-name-error">
                    {registerErrors.name}
                  </FieldError>
                </Field>

                <Field
                  data-invalid={Boolean(registerErrors.email) || undefined}
                >
                  <FieldLabel htmlFor="register-email">Email</FieldLabel>
                  <Input
                    ref={registerEmailRef}
                    id="register-email"
                    name="email"
                    type="email"
                    autoComplete="username"
                    spellCheck={false}
                    enterKeyHint="next"
                    placeholder="you@example.com"
                    required
                    aria-invalid={Boolean(registerErrors.email)}
                    aria-describedby={
                      registerErrors.email ? "register-email-error" : undefined
                    }
                    value={registerEmail}
                    onChange={(event) => {
                      setRegisterEmail(event.target.value)
                      if (registerErrors.email) {
                        setRegisterErrors((prev) => ({
                          ...prev,
                          email: undefined,
                        }))
                      }
                    }}
                    onBlur={() => {
                      if (registerEmail) {
                        setRegisterErrors((prev) => ({
                          ...prev,
                          email: validateEmail(registerEmail),
                        }))
                      }
                    }}
                  />
                  <FieldError id="register-email-error">
                    {registerErrors.email}
                  </FieldError>
                </Field>

                <Field
                  data-invalid={Boolean(registerErrors.password) || undefined}
                >
                  <FieldLabel htmlFor="register-password">Password</FieldLabel>
                  <FieldDescription id="register-password-hint">
                    Use at least 8 characters.
                  </FieldDescription>
                  <InputGroup>
                    <InputGroupInput
                      ref={registerPasswordRef}
                      id="register-password"
                      name="password"
                      type={showRegisterPassword ? "text" : "password"}
                      autoComplete="new-password"
                      minLength={8}
                      enterKeyHint="done"
                      required
                      aria-invalid={Boolean(registerErrors.password)}
                      aria-describedby={
                        registerErrors.password
                          ? "register-password-hint register-password-error"
                          : "register-password-hint"
                      }
                      value={registerPassword}
                      onChange={(event) => {
                        setRegisterPassword(event.target.value)
                        if (registerErrors.password) {
                          setRegisterErrors((prev) => ({
                            ...prev,
                            password: undefined,
                          }))
                        }
                      }}
                      onBlur={() => {
                        if (registerPassword) {
                          setRegisterErrors((prev) => ({
                            ...prev,
                            password: validatePassword(registerPassword, true),
                          }))
                        }
                      }}
                    />
                    <InputGroupAddon align="inline-end">
                      <InputGroupButton
                        size="icon-xs"
                        aria-label={
                          showRegisterPassword
                            ? "Hide password"
                            : "Show password"
                        }
                        aria-pressed={showRegisterPassword}
                        onClick={() =>
                          setShowRegisterPassword((visible) => !visible)
                        }
                      >
                        {showRegisterPassword ? <EyeOffIcon /> : <EyeIcon />}
                      </InputGroupButton>
                    </InputGroupAddon>
                  </InputGroup>
                  <FieldError id="register-password-error">
                    {registerErrors.password}
                  </FieldError>
                </Field>
              </FieldGroup>

              <Button type="submit" className="w-full" disabled={submitting}>
                {submitting && <Spinner data-icon="inline-start" />}
                {submitting ? "Creating account..." : "Create account"}
              </Button>
            </form>
          </TabsContent>
        </Tabs>
      </CardContent>

      <CardFooter>
        <p className="text-xs text-muted-foreground">
          All authentication requests go through the backend server. No keys or
          tokens are stored in the browser.
        </p>
      </CardFooter>

      <div role="status" aria-live="polite" className="sr-only">
        {statusMessage ?? formError ?? ""}
      </div>
    </Card>
  )
}
