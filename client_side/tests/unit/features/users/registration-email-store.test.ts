/**
 * Unit tests for the in-memory store of the registration email
 * (SCREENS S-04, S-05).
 */
import { beforeEach, describe, expect, it } from "vitest";

import {
  forgetRegistrationEmail,
  readRegistrationEmail,
  rememberRegistrationEmail,
} from "@/features/users/registration-email-store";

describe("registration email store", () => {
  beforeEach(() => {
    forgetRegistrationEmail();
  });

  it("test_read_registration_email_returns_null_when_nothing_is_remembered", () => {
    // Arrange: the store is empty after beforeEach.

    // Act
    const registrationEmail = readRegistrationEmail();

    // Assert
    expect(registrationEmail).toBeNull();
  });

  it("test_read_registration_email_returns_email_when_it_was_remembered", () => {
    // Arrange
    rememberRegistrationEmail("rahim@example.com");

    // Act
    const registrationEmail = readRegistrationEmail();

    // Assert
    expect(registrationEmail).toBe("rahim@example.com");
  });

  it("test_forget_registration_email_removes_email_when_it_was_remembered", () => {
    // Arrange
    rememberRegistrationEmail("rahim@example.com");

    // Act
    forgetRegistrationEmail();

    // Assert
    expect(readRegistrationEmail()).toBeNull();
  });
});
