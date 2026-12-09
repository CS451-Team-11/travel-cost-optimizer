import { describe, expect, it } from "vitest"
import { hasErrors, validatePasswordChange, validateProfile } from "./profileValidation"

describe("validateProfile", () => {
  it("accepts a name with blank optional fields", () => {
    expect(hasErrors(validateProfile({ firstName: "Sam", lastName: "", bio: "" }))).toBe(false)
  })
  it("requires a first name", () => {
    expect(validateProfile({ firstName: "  ", lastName: "", bio: "" }).firstName).toMatch(/first name/)
  })
  it("limits name and bio length", () => {
    const errors = validateProfile({ firstName: "x".repeat(101), lastName: "y".repeat(101), bio: "z".repeat(501) })
    expect(errors.firstName && errors.lastName && errors.bio).toBeTruthy()
  })
  it("allows a bio of exactly 500 characters", () => {
    expect(validateProfile({ firstName: "A", lastName: "", bio: "z".repeat(500) }).bio).toBe("")
  })
})

describe("validatePasswordChange", () => {
  const ok = { current: "oldpassword", next: "newpassword1", confirm: "newpassword1" }
  it("accepts a valid change", () => {
    expect(hasErrors(validatePasswordChange(ok))).toBe(false)
  })
  it("requires the current password", () => {
    expect(validatePasswordChange({ ...ok, current: "" }).current).toBeTruthy()
  })
  it("requires 8+ characters", () => {
    expect(validatePasswordChange({ ...ok, next: "short", confirm: "short" }).next).toMatch(/8/)
  })
  it("rejects reusing the current password", () => {
    expect(validatePasswordChange({ current: "samepassword", next: "samepassword", confirm: "samepassword" }).next).toMatch(/different/)
  })
  it("requires the confirmation to match", () => {
    expect(validatePasswordChange({ ...ok, confirm: "other" }).confirm).toBeTruthy()
  })
})
