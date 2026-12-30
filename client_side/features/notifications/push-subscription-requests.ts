/**
 * The requests for the devices with push messages (API_DESIGN §4.3). Each one
 * ends after a time limit, because the steps of a push device wait for them.
 */
import type { PushSubscriptionValues } from "@/features/notifications/push-browser";
import { ApiError, networkErrorCode, requestApi } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";

/** The devices of the user, as the API lists them. */
export type PushDeviceList =
  components["schemas"]["PushSubscriptionListResponse"];

/** One device in the list. */
export type PushDevice = PushDeviceList["items"][number];

/** The longest time for one request. */
export const pushRequestLimitInMilliseconds = 20_000;

/** Send a request, and end it at the limit like one without a network. */
async function sendWithLimit<Answer>(
  send: (signal: AbortSignal) => Promise<Answer>,
): Promise<Answer> {
  const abortController = new AbortController();
  const limitTimer = setTimeout(() => {
    abortController.abort();
  }, pushRequestLimitInMilliseconds);
  try {
    return await send(abortController.signal);
  } catch (requestError) {
    if (!abortController.signal.aborted) {
      throw requestError;
    }
    throw new ApiError({
      status: 0,
      code: networkErrorCode,
      title: "The API did not answer in time.",
      detail: null,
      instance: null,
      fieldErrors: [],
    });
  } finally {
    clearTimeout(limitTimer);
  }
}

/** Tell whether an error says that the user has no such device any more. */
export function isDeviceGoneError(error: unknown): boolean {
  return error instanceof ApiError && error.status === 404;
}

/** Tell whether an error says that push is off on this server. */
export function isPushOffError(error: unknown): boolean {
  return error instanceof ApiError && error.code === "service_unavailable";
}

/**
 * Read the devices of the user.
 *
 * @param accessToken - The token of the user.
 * @returns The list, without any address or key.
 * @throws ApiError when it does not work.
 */
export function requestPushDevices(
  accessToken: string,
): Promise<PushDeviceList> {
  return sendWithLimit((signal) =>
    requestApi("/api/v1/me/push-subscriptions", {
      method: "GET",
      accessToken,
      signal,
    }),
  );
}

/**
 * Save the subscription of this browser for the user.
 *
 * @param accessToken - The token of the user.
 * @param values - The address and the keys.
 * @param deviceDescription - The short text for the list.
 * @returns The saved device.
 * @throws ApiError when it does not work.
 */
export function savePushDevice(
  accessToken: string,
  values: PushSubscriptionValues,
  deviceDescription: string | null,
): Promise<PushDevice> {
  return sendWithLimit((signal) =>
    requestApi("/api/v1/me/push-subscriptions", {
      method: "POST",
      accessToken,
      signal,
      body: { ...values, device_description: deviceDescription },
    }),
  );
}

/**
 * Delete a device of the user.
 *
 * @param accessToken - The token of the user.
 * @param subscriptionId - The id of the device.
 * @throws ApiError when it does not work, also `404` when it is gone already.
 */
export async function deletePushDevice(
  accessToken: string,
  subscriptionId: string,
): Promise<void> {
  await sendWithLimit((signal) =>
    requestApi("/api/v1/me/push-subscriptions/{push_subscription_id}", {
      method: "DELETE",
      accessToken,
      signal,
      pathParameters: { push_subscription_id: subscriptionId },
    }),
  );
}

/**
 * Delete a device while the page is left. The browser sends the request also
 * after a new page has loaded, and nobody waits for the answer.
 *
 * @param accessToken - The token of the user, read before the logout.
 * @param subscriptionId - The id of the device.
 */
export function deletePushDeviceWhileLeaving(
  accessToken: string,
  subscriptionId: string,
): void {
  requestApi("/api/v1/me/push-subscriptions/{push_subscription_id}", {
    method: "DELETE",
    accessToken,
    keepalive: true,
    pathParameters: { push_subscription_id: subscriptionId },
  }).catch(() => {
    // The push service tells the server at the next message.
  });
}
