import { useState, type SubmitEvent } from "react"
import { Navigate, useLocation, useNavigate } from "react-router"
import { useAppState } from "../AppState"
import { AppLogo, Button, Card, Icon, TextField, Title } from "../components/ui"

type Mode = "signin" | "register"

export function LoginScreen() {
  const { username, login, register } = useAppState()
  const navigate = useNavigate()
  const location = useLocation()
  const [mode, setMode] = useState<Mode>("signin")
  const [form, setForm] = useState({ name: "", email: "", password: "" })
  const [errors, setErrors] = useState({ name: "", email: "", password: "" })
  const [serverError, setServerError] = useState("")
  const [busy, setBusy] = useState(false)
  if (username) return <Navigate to="/dashboard" replace />

  const registering = mode === "register"

  const submit = async (event: SubmitEvent) => {
    event.preventDefault()
    const nextErrors = {
      name: registering && !form.name.trim() ? "Enter your name." : "",
      email: /^\S+@\S+\.\S+$/.test(form.email.trim())
        ? ""
        : "Enter a valid email address.",
      password: !form.password
        ? "Enter your password."
        : registering && form.password.length < 8
          ? "Use at least 8 characters."
          : "",
    }
    setErrors(nextErrors)
    setServerError("")
    if (nextErrors.name || nextErrors.email || nextErrors.password) return
    setBusy(true)
    try {
      if (registering) await register(form.email, form.password, form.name)
      else await login(form.email, form.password)
      const from = (location.state as { from?: string } | null)?.from
      navigate(from && from !== "/login" ? from : "/dashboard", { replace: true })
    } catch (error) {
      setServerError(error instanceof Error ? error.message : "Something went wrong.")
    } finally {
      setBusy(false)
    }
  }

  const switchMode = () => {
    setMode(registering ? "signin" : "register")
    setErrors({ name: "", email: "", password: "" })
    setServerError("")
  }

  return (
    <div className="relative flex min-h-screen items-center justify-center overflow-hidden bg-background px-4 py-10">
      <div className="ambient-orb -left-28 -top-24 bg-indigo-300" />
      <div className="ambient-orb -bottom-32 -right-20 bg-orange-200" />
      <Card className="relative w-full max-w-md p-7 sm:p-9">
        <div className="mb-8">
          <AppLogo />
        </div>
        <Title>{registering ? "Create your account" : "Welcome back"}</Title>
        <p className="mt-2 text-sm leading-6 text-muted-foreground">
          {registering
            ? "Save trips and split costs with friends."
            : "Sign in to plan smarter road trips and keep every estimate in one place."}
        </p>
        <form className="mt-7 space-y-5" onSubmit={submit} noValidate>
          {registering && (
            <TextField
              label="Name"
              autoComplete="name"
              value={form.name}
              error={errors.name}
              onChange={(event) => setForm({ ...form, name: event.target.value })}
            />
          )}
          <TextField
            label="Email"
            type="email"
            autoComplete="email"
            value={form.email}
            error={errors.email}
            onChange={(event) => setForm({ ...form, email: event.target.value })}
          />
          <TextField
            label="Password"
            type="password"
            autoComplete={registering ? "new-password" : "current-password"}
            value={form.password}
            error={errors.password}
            onChange={(event) =>
              setForm({ ...form, password: event.target.value })
            }
          />
          {serverError && (
            <p role="alert" className="text-sm font-semibold text-rose-600">
              {serverError}
            </p>
          )}
          <Button type="submit" className="w-full" disabled={busy}>
            {busy ? "Please wait…" : registering ? "Create account" : "Sign in"}{" "}
            <Icon name="arrow" className="size-4" />
          </Button>
        </form>
        <button
          type="button"
          onClick={switchMode}
          className="mt-5 w-full text-center text-sm font-semibold text-primary hover:underline"
        >
          {registering
            ? "Already have an account? Sign in"
            : "New here? Create an account"}
        </button>
      </Card>
    </div>
  )
}
