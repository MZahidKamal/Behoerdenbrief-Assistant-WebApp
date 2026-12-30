/**
 * No sent secret stays in a form after its page was left, also after a failed
 * request (MEMORY K-136, K-137). Next.js
 * keeps the page before hidden in the document with React Activity, so these
 * tests hide the form in the same way and show it again, like "Back".
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { Activity, type ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { PasswordChangeForm } from "@/features/profile/components/PasswordChangeForm";
import { LoginForm } from "@/features/users/components/LoginForm";
import { NewPasswordForm } from "@/features/users/components/NewPasswordForm";
import { RegistrationForm } from "@/features/users/components/RegistrationForm";
import { SecondFactorStep } from "@/features/users/components/SecondFactorStep";
import { VerificationCodeForm } from "@/features/users/components/VerificationCodeForm";
import { forgetRegistrationEmail } from "@/features/users/registration-email-store";
import { ApiError } from "@/lib/api/client";
import type { AuthSessionStatus } from "@/lib/AuthSessionProvider";
import englishMessages from "@/messages/en.json";
import { buildOwnAccount } from "@/tests/support/own-account";
import {
  buildFactorList,
  buildTotpFactor,
  testChallengeId,
  testTotpFactorId,
} from "@/tests/support/second-factor";

// The mocks are created before vi.mock runs, so the factories can use them.
const fakes = vi.hoisted(() => ({
  requestApi: vi.fn(),
  signInWithPassword: vi.fn(),
  router: { push: vi.fn(), replace: vi.fn() },
  session: {
    status: "unauthenticated" as AuthSessionStatus,
    getAccessToken: async () => "invented-access-token",
  },
  // Reads the values that react-hook-form keeps, for every form of a test.
  formValueReaders: new Set<() => unknown>(),
}));

vi.mock("react-hook-form", async (importOriginal) => {
  const original = await importOriginal<typeof import("react-hook-form")>();
  return {
    ...original,
    useForm: (options: Parameters<typeof original.useForm>[0]) => {
      const form = original.useForm(options);
      fakes.formValueReaders.add(form.getValues);
      return form;
    },
  };
});

vi.mock("@/lib/api/client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/client")>()),
  requestApi: fakes.requestApi,
}));

vi.mock("@/lib/supabase", () => ({
  getSupabaseAuthClient: () => ({
    signInWithPassword: fakes.signInWithPassword,
    signOut: async () => ({ error: null }),
    getSession: async () => ({
      data: { session: { access_token: "invented-aal1-access-token" } },
      error: null,
    }),
    mfa: {
      listFactors: async () =>
        buildFactorList([buildTotpFactor(testTotpFactorId, "verified")]),
      challenge: async () => ({ data: { id: testChallengeId }, error: null }),
      verify: async () => ({
        data: { access_token: "invented-aal2-access-token" },
        error: null,
      }),
    },
  }),
}));

vi.mock("@/lib/AuthSessionProvider", () => ({
  useAuthSession: () => fakes.session,
}));

vi.mock("next/navigation", () => ({ useRouter: () => fakes.router }));

const { registration, login, passwordReset, verificationCode, profile } =
  englishMessages;
const testEmail = "rahim@example.com";
const testPassword = "an-invented-passphrase";
const testNewPassword = "another-made-up-passphrase";
const testCode = "482913";

/**
 * Render a form on a page that can be hidden and shown again.
 *
 * @param buildForm - Gives the form; a new element for each render, because
 *   React skips the render of the same element.
 * @returns A function that renders the page again, visible or hidden.
 */
function renderOnPage(buildForm: () => ReactNode) {
  const queryClient = new QueryClient();
  const buildElement = (mode: "visible" | "hidden") => (
    <NextIntlClientProvider locale="en" messages={englishMessages}>
      <QueryClientProvider client={queryClient}>
        <Activity mode={mode}>
          <div>{buildForm()}</div>
        </Activity>
      </QueryClientProvider>
    </NextIntlClientProvider>
  );
  const { rerender } = render(buildElement("visible"));
  return (mode: "visible" | "hidden") => rerender(buildElement(mode));
}

/** Type a value into the field with this label and leave the field. */
function typeIntoField(label: string, value: string) {
  const field = screen.getByLabelText(label);
  fireEvent.change(field, { target: { value } });
}

/** Press the button with this name. */
function pressButton(name: string) {
  fireEvent.click(screen.getByRole("button", { name }));
}

/** Fill the registration with invented data and send it. */
function sendRegistration() {
  typeIntoField(registration.emailLabel, testEmail);
  typeIntoField(registration.firstNameLabel, "Rahim");
  typeIntoField(registration.lastNameLabel, "Uddin");
  typeIntoField(registration.dateOfBirthLabel, "14.05.1990");
  typeIntoField(registration.passwordLabel, testPassword);
  for (const name of [
    registration.disclaimerConsentLabel,
    registration.privacyConsentLabel,
  ]) {
    fireEvent.click(screen.getByRole("checkbox", { name }));
  }
  pressButton(registration.submit);
}

/**
 * Let the fake Supabase accept the password and send the login.
 *
 * @param hasSecondFactor - Whether the user has 2FA.
 */
function sendLogin(hasSecondFactor: boolean) {
  const user = {
    id: "user-id",
    factors: hasSecondFactor ? [{ status: "verified" }] : [],
  };
  fakes.signInWithPassword.mockResolvedValue({
    data: { user, session: { access_token: "invented-token", user } },
    error: null,
  });
  typeIntoField(login.emailLabel, testEmail);
  typeIntoField(login.passwordLabel, testPassword);
  pressButton(login.submit);
}

/** Let the API refuse every request. */
function refuseApiRequests() {
  fakes.requestApi.mockRejectedValue(
    new ApiError({
      status: 503,
      code: "service_unavailable",
      title: "Request failed",
      detail: null,
      instance: "/api/v1/registrations",
      fieldErrors: [],
    }),
  );
}

/** Say where a secret still is: in a field or in the state of a form. */
function findSecret(secret: string): string[] {
  const fields = [...document.querySelectorAll("input")]
    .filter((field) => field.value === secret)
    .map((field) => `field ${field.id}`);
  const states = [...fakes.formValueReaders]
    .filter((readValues) => JSON.stringify(readValues()).includes(secret))
    .map(() => "form state");
  return [...fields, ...states];
}

beforeEach(() => {
  fakes.requestApi.mockReset();
  fakes.requestApi.mockResolvedValue(buildOwnAccount());
  fakes.signInWithPassword.mockReset();
  fakes.router.push.mockReset();
  fakes.router.replace.mockReset();
  fakes.session.status = "unauthenticated";
  fakes.formValueReaders.clear();
  forgetRegistrationEmail();
});

describe("typed secrets after success", () => {
  it("test_registration_password_is_gone_when_page_is_left", async () => {
    const renderPage = renderOnPage(() => <RegistrationForm />);
    sendRegistration();
    await waitFor(() => expect(fakes.router.push).toHaveBeenCalled());

    renderPage("hidden");

    expect(findSecret(testPassword)).toEqual([]);
    // "Back": the other values are there, the password is empty, no error.
    renderPage("visible");
    expect(screen.getByLabelText(registration.passwordLabel)).toHaveProperty("value","");
    expect(screen.getByLabelText(registration.emailLabel)).toHaveProperty("value",
      testEmail,
    );
    expect(document.querySelector("[aria-invalid=true]")).toBeNull();
  });

  it("test_registration_password_shows_until_next_page_when_accepted", async () => {
    renderOnPage(() => <RegistrationForm />);

    sendRegistration();
    await waitFor(() => expect(fakes.router.push).toHaveBeenCalled());

    // An empty field before the page changes would be a visible flicker.
    expect(screen.getByLabelText(registration.passwordLabel)).toHaveProperty("value",
      testPassword,
    );
  });

  it("test_registration_password_is_gone_when_page_is_left_after_error", async () => {
    refuseApiRequests();
    const renderPage = renderOnPage(() => <RegistrationForm />);
    sendRegistration();
    await screen.findByText(registration.apiErrorTitle);
    // For a second try the password is still there.
    expect(screen.getByLabelText(registration.passwordLabel)).toHaveProperty("value",
      testPassword,
    );

    renderPage("hidden");

    expect(findSecret(testPassword)).toEqual([]);
    renderPage("visible");
    expect(screen.getByLabelText(registration.emailLabel)).toHaveProperty("value",
      testEmail,
    );
  });

  it("test_registration_password_stays_when_form_was_not_sent", () => {
    const renderPage = renderOnPage(() => <RegistrationForm />);
    typeIntoField(registration.passwordLabel, testPassword);

    // The user reads another page, such as the privacy terms, and comes back.
    renderPage("hidden");
    renderPage("visible");

    expect(screen.getByLabelText(registration.passwordLabel)).toHaveProperty("value",
      testPassword,
    );
  });

  it("test_registration_password_is_gone_when_browser_leaves_the_app", async () => {
    refuseApiRequests();
    renderOnPage(() => <RegistrationForm />);
    sendRegistration();
    await screen.findByText(registration.apiErrorTitle);

    // The browser can keep the page in memory for its "Back".
    act(() => {
      window.dispatchEvent(new Event("pagehide"));
    });

    expect(findSecret(testPassword)).toEqual([]);
  });

  it("test_new_password_is_gone_when_page_is_left_after_error", async () => {
    refuseApiRequests();
    const renderPage = renderOnPage(() => (
      <NewPasswordForm onNewLinkNeeded={vi.fn()} />
    ));
    typeIntoField(passwordReset.newPasswordLabel, testNewPassword);
    typeIntoField(passwordReset.passwordRepeatLabel, testNewPassword);
    pressButton(passwordReset.newPasswordSubmit);
    await screen.findByText(passwordReset.apiErrorTitle);

    renderPage("hidden");

    expect(findSecret(testNewPassword)).toEqual([]);
  });

  it("test_email_code_is_gone_when_a_new_code_was_asked_after_it", async () => {
    refuseApiRequests();
    const renderPage = renderOnPage(() => <VerificationCodeForm />);
    typeIntoField(verificationCode.emailLabel, testEmail);
    typeIntoField(verificationCode.codeLabel, testCode);
    pressButton(verificationCode.submit);
    await screen.findByText(verificationCode.apiErrorTitle);
    fakes.requestApi.mockReset();
    // "Send code again" forgets the first request, but the code was sent.
    pressButton(verificationCode.resendButton);
    await waitFor(() => expect(fakes.requestApi).toHaveBeenCalled());

    await act(async () => renderPage("hidden"));

    expect(findSecret(testCode)).toEqual([]);
  });

  it("test_login_password_is_gone_when_page_is_left", async () => {
    const renderPage = renderOnPage(() => <LoginForm />);
    sendLogin(false);
    await waitFor(() => expect(fakes.router.replace).toHaveBeenCalled());

    renderPage("hidden");

    expect(findSecret(testPassword)).toEqual([]);
    renderPage("visible");
    expect(screen.getByLabelText(login.passwordLabel)).toHaveProperty("value","");
    expect(document.querySelector("[aria-invalid=true]")).toBeNull();
  });

  it("test_login_password_is_gone_when_second_factor_is_asked", async () => {
    const renderPage = renderOnPage(() => <LoginForm />);
    sendLogin(true);
    await waitFor(() => expect(fakes.signInWithPassword).toHaveBeenCalled());
    fakes.session.status = "second_factor_required";
    renderPage("visible");
    await screen.findByText(login.secondFactorTitle);

    await waitFor(() => expect(findSecret(testPassword)).toEqual([]));

    // Cancel shows the login form again, now with an empty password.
    fakes.session.status = "unauthenticated";
    pressButton(login.secondFactorCancel);
    expect(await screen.findByLabelText(login.passwordLabel)).toHaveProperty("value","");
  });

  it("test_second_factor_code_is_gone_when_page_is_left", async () => {
    const onLoggedIn = vi.fn();
    const renderPage = renderOnPage(() => (
      <SecondFactorStep onLoggedIn={onLoggedIn} onCancelled={vi.fn()} />
    ));
    typeIntoField(login.secondFactorCodeLabel, testCode);
    pressButton(login.secondFactorSubmit);
    await waitFor(() => expect(onLoggedIn).toHaveBeenCalled());

    renderPage("hidden");

    expect(findSecret(testCode)).toEqual([]);
  });

  it("test_changed_passwords_are_gone_when_page_is_left_while_saving", async () => {
    // The answer never comes, so the parent cannot remove the form.
    fakes.signInWithPassword.mockReturnValue(new Promise(() => {}));
    const renderPage = renderOnPage(() => (
      <PasswordChangeForm email={testEmail} onClosed={vi.fn()} />
    ));
    typeIntoField(profile.currentPasswordLabel, testPassword);
    typeIntoField(profile.newPasswordLabel, testNewPassword);
    typeIntoField(profile.passwordRepeatLabel, testNewPassword);
    pressButton(profile.savePasswordButton);
    await waitFor(() => expect(fakes.signInWithPassword).toHaveBeenCalled());

    renderPage("hidden");

    expect(findSecret(testPassword)).toEqual([]);
    expect(findSecret(testNewPassword)).toEqual([]);
  });

  it("test_email_code_is_gone_when_page_is_left", async () => {
    const renderPage = renderOnPage(() => <VerificationCodeForm />);
    typeIntoField(verificationCode.emailLabel, testEmail);
    typeIntoField(verificationCode.codeLabel, testCode);
    pressButton(verificationCode.submit);
    await screen.findByText(verificationCode.successTitle);

    await act(async () => renderPage("hidden"));

    expect(findSecret(testCode)).toEqual([]);
  });
});
