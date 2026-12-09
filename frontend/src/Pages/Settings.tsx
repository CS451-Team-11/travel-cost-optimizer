import { useState, type SubmitEvent } from "react"
import { Page } from "../components/Layout"
import { Button, Card, TextField, Title } from "../components/ui"
import { changePassword } from "../lib/api"
import {
  hasErrors,
  validatePasswordChange,
  type PasswordForm,
} from "../lib/profileValidation"

const EMPTY: PasswordForm = { current: "", next: "", confirm: "" }
const NO_ERRORS = { current: "", next: "", confirm: "" }

export function SettingsScreen() {
  const [form, setForm] = useState<PasswordForm>(EMPTY)
  const [errors, setErrors] = useState(NO_ERRORS)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState("")
  const [serverError, setServerError] = useState("")

  const set = (field: keyof PasswordForm, value: string) => {
    setForm({ ...form, [field]: value })
    setMessage("")
  }

  const submit = async (event: SubmitEvent) => {
    event.preventDefault()
    const next = validatePasswordChange(form)
    setErrors(next)
    setServerError("")
    setMessage("")
    if (hasErrors(next)) return
    setBusy(true)
    try {
      await changePassword(form.current, form.next)
      setForm(EMPTY)
      setMessage("Your password was changed.")
    } catch (error) {
      setServerError(error instanceof Error ? error.message : "Something went wrong.")
    } finally {
      setBusy(false)
    }
  }

  return (
    <Page className="max-w-2xl">
      <Title>Settings</Title>
      <Card className="mt-7 p-6 sm:p-8">
        <h2 className="text-base font-extrabold text-foreground">Change password</h2>
        <p className="mt-1 text-sm leading-6 text-muted-foreground">
          You’ll stay signed in on this device. Other devices stay signed in until
          their sign-in expires.
        </p>
        <form className="mt-6 space-y-5" onSubmit={submit} noValidate>
          <TextField
            label="Current password"
            type="password"
            autoComplete="current-password"
            value={form.current}
            error={errors.current}
            onChange={(event) => set("current", event.target.value)}
          />
          <TextField
            label="New password"
            type="password"
            autoComplete="new-password"
            value={form.next}
            error={errors.next}
            onChange={(event) => set("next", event.target.value)}
          />
          <TextField
            label="Confirm new password"
            type="password"
            autoComplete="new-password"
            value={form.confirm}
            error={errors.confirm}
            onChange={(event) => set("confirm", event.target.value)}
          />
          {serverError && (
            <p role="alert" className="text-sm font-semibold text-rose-600">
              {serverError}
            </p>
          )}
          {message && (
            <p role="status" className="text-sm font-semibold text-emerald-700">
              {message}
            </p>
          )}
          <Button type="submit" disabled={busy}>
            {busy ? "Saving…" : "Change password"}
          </Button>
        </form>
      </Card>
    </Page>
  )
}
