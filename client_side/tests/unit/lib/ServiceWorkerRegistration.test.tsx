/**
 * Component tests for ServiceWorkerRegistration (MEMORY D-149).
 * jsdom has no service worker support, so each test that needs it adds a
 * fake `navigator.serviceWorker` and removes it again afterwards.
 */
import { render } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ServiceWorkerRegistration } from "@/lib/ServiceWorkerRegistration";

// Adds a fake navigator.serviceWorker whose register function is given.
function installFakeServiceWorkerContainer(register: ReturnType<typeof vi.fn>) {
  Object.defineProperty(navigator, "serviceWorker", {
    value: { register },
    configurable: true,
  });
}

describe("ServiceWorkerRegistration", () => {
  afterEach(() => {
    Reflect.deleteProperty(navigator, "serviceWorker");
  });

  it("test_render_registration_registers_worker_with_root_scope_and_no_http_cache_when_browser_supports_it", () => {
    // Arrange
    const register = vi.fn(() => Promise.resolve({}));
    installFakeServiceWorkerContainer(register);

    // Act
    render(<ServiceWorkerRegistration />);

    // Assert
    expect(register).toHaveBeenCalledExactlyOnceWith("/service-worker.js", {
      scope: "/",
      updateViaCache: "none",
    });
  });

  it("test_render_registration_registers_only_once_when_component_renders_again", () => {
    // Arrange
    const register = vi.fn(() => Promise.resolve({}));
    installFakeServiceWorkerContainer(register);
    const { rerender } = render(<ServiceWorkerRegistration />);

    // Act
    rerender(<ServiceWorkerRegistration />);

    // Assert
    expect(register).toHaveBeenCalledOnce();
  });

  it("test_render_registration_shows_nothing_when_rendered", () => {
    // Arrange
    installFakeServiceWorkerContainer(vi.fn(() => Promise.resolve({})));

    // Act
    const { container } = render(<ServiceWorkerRegistration />);

    // Assert
    expect(container.innerHTML).toBe("");
  });

  it("test_render_registration_does_not_throw_when_browser_has_no_service_worker", () => {
    // Act and Assert: an error inside the effect would make render throw.
    expect(() => render(<ServiceWorkerRegistration />)).not.toThrow();
  });

  it("test_render_registration_handles_failed_register_when_browser_rejects_it", () => {
    // Arrange: register gives an object whose catch is a spy, so the test
    // sees whether the component handles a failure, without a real
    // unhandled rejection.
    const catchFailedRegistration = vi.fn();
    installFakeServiceWorkerContainer(vi.fn(() => ({ catch: catchFailedRegistration })));

    // Act
    render(<ServiceWorkerRegistration />);

    // Assert
    expect(catchFailedRegistration).toHaveBeenCalledExactlyOnceWith(expect.any(Function));
    const handleRegistrationFailure = catchFailedRegistration.mock.calls[0][0];
    expect(() => handleRegistrationFailure(new Error("Registration blocked"))).not.toThrow();
  });
});
