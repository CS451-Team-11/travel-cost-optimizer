export const BIO_MAX = 500
export const NAME_MAX = 100
export const PASSWORD_MIN = 8

export interface ProfileForm {
  firstName: string
  lastName: string
  bio: string
}

export function validateProfile(form: ProfileForm) {
  return {
    firstName: !form.firstName.trim()
      ? "Enter your first name."
      : form.firstName.trim().length > NAME_MAX
        ? `Use ${NAME_MAX} characters or fewer.`
        : "",
    lastName:
      form.lastName.trim().length > NAME_MAX
        ? `Use ${NAME_MAX} characters or fewer.`
        : "",
    bio:
      form.bio.trim().length > BIO_MAX
        ? `Keep your bio under ${BIO_MAX} characters.`
        : "",
  }
}

export interface PasswordForm {
  current: string
  next: string
  confirm: string
}

export function validatePasswordChange(form: PasswordForm) {
  return {
    current: form.current ? "" : "Enter your current password.",
    next:
      form.next.length < PASSWORD_MIN
        ? `Use at least ${PASSWORD_MIN} characters.`
        : form.next === form.current
          ? "Choose a password different from your current one."
          : "",
    confirm: form.confirm === form.next ? "" : "The passwords don’t match.",
  }
}

export const hasErrors = (errors: Record<string, string>) =>
  Object.values(errors).some(Boolean)
