import { expect, type APIRequestContext } from "@playwright/test";

const mailpitApiUrl = "http://127.0.0.1:54324/api/v1";
const emailTimeLimitMilliseconds = 15_000;

/** The fields of an email in the Mailpit search that the tests read. */
interface FoundEmail {
  ID: string;
  Created: string;
  To: { Address: string }[];
}

/**
 * Find the emails to exactly one address.
 *
 * @param request - The request context of the test.
 * @param emailAddress - The exact address of the test user.
 * @returns The emails, in any order.
 */
export async function findEmails(
  request: APIRequestContext,
  emailAddress: string,
): Promise<FoundEmail[]> {
  const response = await request.get(`${mailpitApiUrl}/search`, {
    params: { query: `to:"${emailAddress}"` },
  });
  expect(response.ok()).toBe(true);
  const { messages } = (await response.json()) as { messages: FoundEmail[] };
  // The search also finds parts of an address, so compare all of it.
  return messages.filter((email) =>
    email.To.some((to) => to.Address === emailAddress),
  );
}

/**
 * Wait for the newest email to an address and read its 6-digit code. The code
 * comes from the local Mailpit and not from the Admin API of Supabase, so the
 * test also proves that the email was really sent (MEMORY K-06).
 *
 * @param request - The request context of the test.
 * @param emailAddress - The exact address of the test user.
 * @returns The code.
 */
export async function readVerificationCode(
  request: APIRequestContext,
  emailAddress: string,
): Promise<string> {
  let newestEmail: FoundEmail | undefined;
  await expect(async () => {
    newestEmail = (await findEmails(request, emailAddress))
      .sort((first, second) => Date.parse(second.Created) - Date.parse(first.Created))
      .at(0);
    expect(newestEmail, "an email to the test user").toBeDefined();
  }).toPass({ timeout: emailTimeLimitMilliseconds });

  const response = await request.get(
    `${mailpitApiUrl}/message/${newestEmail?.ID}`,
  );
  const { Text: emailText } = (await response.json()) as { Text: string };
  const code = /\b\d{6}\b/.exec(emailText)?.[0];
  expect(code, "a 6-digit code in the email").toBeDefined();
  return code ?? "";
}
