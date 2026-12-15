/**
 * The email of the last successful registration, for the code page
 * (SCREENS S-04, S-05). It stays only in the memory of the browser tab:
 * never in the URL and never in browser storage. A page reload clears
 * it; the code page then asks for the email again.
 */

// The remembered email, or null when there is none.
let registrationEmail: string | null = null;

/**
 * Remember the email of a successful registration.
 *
 * @param email - The email that was sent to the API.
 */
export function rememberRegistrationEmail(email: string): void {
  registrationEmail = email;
}

/**
 * Give the remembered email.
 *
 * @returns The email, or null when none is remembered.
 */
export function readRegistrationEmail(): string | null {
  return registrationEmail;
}

/** Forget the remembered email, for example after the code is confirmed. */
export function forgetRegistrationEmail(): void {
  registrationEmail = null;
}
