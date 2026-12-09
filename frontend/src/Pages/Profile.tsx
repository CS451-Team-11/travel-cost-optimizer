import { useEffect, useState, type SubmitEvent } from "react"
import { Page } from "../components/Layout"
import { useAppState } from "../AppState"
import { Button, Card, TextField, Title } from "../components/ui"
import { getProfile } from "../lib/api"
import {
  BIO_MAX,
  hasErrors,
  validateProfile,
  type ProfileForm,
} from "../lib/profileValidation"

const EMPTY: ProfileForm = { firstName: "", lastName: "", bio: "" }

export function ProfileScreen() {
  const { updateProfile } = useAppState()
  const [email, setEmail] = useState("")
  const [form, setForm] = useState<ProfileForm>(EMPTY)
  const [errors, setErrors] = useState({ firstName: "", lastName: "", bio: "" })
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState("")
  const [serverError, setServerError] = useState("")

  useEffect(() => {
    let cancelled = false
    getProfile()
      .then((profile) => {
        if (cancelled) return
        setEmail(profile.email)
        setForm({
          firstName: profile.firstName,
          lastName: profile.lastName ?? "",
          bio: profile.bio ?? "",
        })
      })
      .catch((error) => {
        if (!cancelled)
          setServerError(error instanceof Error ? error.message : "Something went wrong.")
      })
      .finally(() => !cancelled && setLoading(false))
    return () => {
      cancelled = true
    }
  }, [])

  const set = (field: keyof ProfileForm, value: string) => {
    setForm({ ...form, [field]: value })
    setMessage("")
  }

  const submit = async (event: SubmitEvent) => {
    event.preventDefault()
    const next = validateProfile(form)
    setErrors(next)
    setServerError("")
    setMessage("")
    if (hasErrors(next)) return
    setBusy(true)
    try {
      const saved = await updateProfile(form)
      setForm({
        firstName: saved.firstName,
        lastName: saved.lastName ?? "",
        bio: saved.bio ?? "",
      })
      setMessage("Your profile was saved.")
    } catch (error) {
      setServerError(error instanceof Error ? error.message : "Something went wrong.")
    } finally {
      setBusy(false)
    }
  }

  return (
    <Page className="max-w-2xl">
      <Title>Your profile</Title>
      <p className="mt-2 text-sm leading-6 text-muted-foreground">
        This is how you appear to the friends on your trips.
      </p>
      <Card className="mt-7 p-6 sm:p-8">
        {loading ? (
          <p className="text-sm text-muted-foreground">Loading your profile…</p>
        ) : (
          <form className="space-y-5" onSubmit={submit} noValidate>
            <div>
              <div className="text-sm font-semibold text-foreground">Email</div>
              <div className="mt-1 text-sm text-muted-foreground">{email}</div>
            </div>
            <TextField
              label="First name"
              autoComplete="given-name"
              value={form.firstName}
              error={errors.firstName}
              onChange={(event) => set("firstName", event.target.value)}
            />
            <TextField
              label="Last name (optional)"
              autoComplete="family-name"
              value={form.lastName}
              error={errors.lastName}
              onChange={(event) => set("lastName", event.target.value)}
            />
            <label className="block">
              <span className="text-sm font-semibold text-foreground">
                Bio (optional)
              </span>
              <textarea
                rows={4}
                value={form.bio}
                onChange={(event) => set("bio", event.target.value)}
                className="mt-1 w-full rounded-xl border border-border bg-white px-3 py-2 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              />
              <span className="mt-1 flex justify-between text-xs text-muted-foreground">
                <span role={errors.bio ? "alert" : undefined} className="text-rose-600">
                  {errors.bio}
                </span>
                <span>
                  {form.bio.length}/{BIO_MAX}
                </span>
              </span>
            </label>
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
              {busy ? "Saving…" : "Save profile"}
            </Button>
          </form>
        )}
      </Card>
    </Page>
  )
}
