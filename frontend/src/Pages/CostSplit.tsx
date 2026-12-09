import { useEffect, useState } from "react"
import { useNavigate, useParams } from "react-router"
import { useAppState } from "../AppState"
import { Page } from "../components/Layout"
import { Button, Card, Icon, SectionTitle, Title } from "../components/ui"
import * as api from "../lib/api"

const money = (cents: number) => `$${(cents / 100).toFixed(2)}`

export function CostSplitScreen() {
  const { planId = "" } = useParams()
  const { plans, plansLoaded, userId, replacePlan } = useAppState()
  const navigate = useNavigate()
  const plan = plans.find((item) => item.id === planId)
  const [split, setSplit] = useState<api.Split | null>(null)
  const [error, setError] = useState("")
  const [busy, setBusy] = useState(false)
  const [copied, setCopied] = useState(false)

  useEffect(() => {
    if (!plan) return
    let cancelled = false
    api
      .getSplit(planId)
      .then((result) => !cancelled && setSplit(result))
      .catch((e: unknown) =>
        !cancelled && setError(e instanceof Error ? e.message : "Something went wrong."),
      )
    return () => {
      cancelled = true
    }
  }, [planId, plan?.id]) // eslint-disable-line react-hooks/exhaustive-deps

  if (!plan) {
    return (
      <Page className="max-w-xl">
        <Card className="p-8 text-center">
          <Icon name="people" className="mx-auto size-9 text-primary" />
          <div className="mt-4">
            <Title>{plansLoaded ? "Plan not found" : "Loading…"}</Title>
          </div>
          {plansLoaded && (
            <>
              <p className="mt-2 text-sm text-muted-foreground">
                This saved plan may no longer be available.
              </p>
              <Button className="mt-6" onClick={() => navigate("/dashboard")}>
                Back to dashboard
              </Button>
            </>
          )}
        </Card>
      </Page>
    )
  }

  const isOwner = plan.isOwner !== false
  const me = split?.members.find((m) => m.userId === userId)

  const run = async (action: () => Promise<void>) => {
    setBusy(true)
    setError("")
    try {
      await action()
    } catch (e) {
      setError(e instanceof Error ? e.message : "Something went wrong.")
    } finally {
      setBusy(false)
    }
  }

  const pay = (memberId?: number) =>
    run(async () => setSplit(await api.markPaid(planId, memberId)))

  const newCode = () =>
    run(async () => replacePlan(await api.regenerateJoinCode(planId)))

  const copyCode = async () => {
    try {
      await navigator.clipboard.writeText(plan.joinCode ?? "")
      setCopied(true)
      window.setTimeout(() => setCopied(false), 2000)
    } catch {
      // clipboard unavailable: the code is shown on screen to copy by hand
    }
  }

  const travelers = split?.members.length ?? plan.members?.length ?? 1

  return (
    <Page className="max-w-3xl">
      <Card className="overflow-hidden">
        <div className="border-b border-border p-6 sm:p-8">
          <div className="flex size-12 items-center justify-center rounded-2xl bg-indigo-50 text-primary">
            <Icon name="people" className="size-6" />
          </div>
          <div className="mt-5">
            <Title>Split the trip cost</Title>
          </div>
          <p className="mt-2 max-w-xl text-sm leading-6 text-muted-foreground">
            {plan.name}. Everyone, including the driver, pays an equal share.
            Passengers pay the driver back.
          </p>
        </div>

        <div className="space-y-5 p-6 sm:p-8">
          {isOwner && plan.joinCode && (
            <div className="rounded-2xl border border-indigo-100 bg-indigo-50/60 p-5">
              <SectionTitle>Invite friends with a code</SectionTitle>
              <p className="mt-1 text-xs text-muted-foreground">
                Friends enter this code on their dashboard to join (up to four
                passengers).
              </p>
              <div className="mt-3 flex flex-wrap items-center gap-3">
                <span className="rounded-xl bg-white px-4 py-2 font-mono text-2xl font-extrabold tracking-widest text-foreground">
                  {plan.joinCode}
                </span>
                <Button variant="secondary" onClick={copyCode}>
                  {copied ? "Copied" : "Copy"}
                </Button>
                <Button variant="ghost" disabled={busy} onClick={newCode}>
                  New code
                </Button>
              </div>
            </div>
          )}

          {error && (
            <p role="alert" className="text-sm font-semibold text-rose-600">
              {error}
            </p>
          )}

          {!split ? (
            !error && <p className="text-sm text-muted-foreground">Loading…</p>
          ) : (
            <>
              <div className="gradient-card rounded-2xl p-5 text-white sm:p-6">
                <div className="flex flex-col gap-5 sm:flex-row sm:items-end sm:justify-between">
                  <div>
                    <div className="text-xs font-bold uppercase tracking-widest text-indigo-100">
                      Trip total
                    </div>
                    <div className="mt-2 text-3xl font-extrabold">
                      {money(split.totalCents)}
                    </div>
                    <div className="mt-2 text-xs text-indigo-100">
                      Fuel or charging plus tolls
                    </div>
                  </div>
                  <div className="rounded-xl border border-white/20 bg-white/10 px-4 py-3 sm:text-right">
                    <div className="text-xs font-semibold text-indigo-100">
                      Equal split
                    </div>
                    <div className="mt-1 text-lg font-extrabold">
                      {money(split.members[0]?.shareCents ?? 0)} each
                    </div>
                    <div className="mt-1 text-xs text-indigo-100">
                      {travelers} {travelers === 1 ? "traveler" : "travelers"}
                    </div>
                  </div>
                </div>
              </div>

              <div>
                <div className="mb-3">
                  <SectionTitle>Who pays what</SectionTitle>
                </div>
                <div className="overflow-hidden rounded-2xl border border-border">
                  {split.members.map((m, index) => (
                    <div
                      key={m.userId}
                      className={`flex items-center gap-3 bg-white p-4 ${
                        index ? "border-t border-border" : ""
                      }`}
                    >
                      <span className="flex size-11 shrink-0 items-center justify-center rounded-full bg-indigo-50 text-primary">
                        <Icon name="user" className="size-5" />
                      </span>
                      <div className="min-w-0 flex-1">
                        <div className="truncate text-sm font-extrabold text-foreground">
                          {m.userId === userId ? "You" : m.name}
                        </div>
                        <div className="mt-0.5 text-xs text-muted-foreground">
                          {m.isOwner ? "Driver · fronts the costs" : "Passenger"}
                        </div>
                      </div>
                      <div className="text-right">
                        <div className="text-sm font-extrabold text-foreground">
                          {money(m.shareCents)}
                        </div>
                        <div
                          className={`mt-0.5 text-xs font-semibold ${
                            m.isOwner || m.owedCents === 0
                              ? "text-emerald-600"
                              : "text-muted-foreground"
                          }`}
                        >
                          {m.isOwner
                            ? "Your share"
                            : m.paidCents > m.shareCents
                              ? // the trip got cheaper after they paid
                                `Paid · ${money(m.paidCents - m.shareCents)} back`
                              : m.owedCents === 0
                                ? "Paid"
                                : `Owes ${money(m.owedCents)}`}
                        </div>
                      </div>
                      {isOwner && !m.isOwner && m.owedCents > 0 && (
                        <Button
                          variant="secondary"
                          className="min-h-9 px-3 py-1.5"
                          disabled={busy}
                          onClick={() => pay(m.userId)}
                        >
                          Mark paid
                        </Button>
                      )}
                    </div>
                  ))}
                </div>
              </div>

              {!isOwner && me && me.owedCents > 0 && (
                <Button disabled={busy} onClick={() => pay()}>
                  <Icon name="check" className="size-4" /> I’ve paid my{" "}
                  {money(me.owedCents)}
                </Button>
              )}
            </>
          )}

          <div className="rounded-xl bg-slate-50 px-4 py-3 text-xs leading-5 text-muted-foreground">
            This only tracks who has paid. No money moves through the app —
            pay your driver directly, then mark it paid here.
          </div>
        </div>

        <div className="flex flex-col-reverse gap-3 border-t border-border bg-slate-50/70 p-5 sm:flex-row sm:justify-between">
          <Button variant="ghost" onClick={() => navigate(`/plans/${plan.id}`)}>
            Back to trip
          </Button>
          <Button onClick={() => navigate("/dashboard")}>
            Dashboard <Icon name="arrow" className="size-4" />
          </Button>
        </div>
      </Card>
    </Page>
  )
}
