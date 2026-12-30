/**
 * Hook for a request that sends a secret, such as a password or a code
 * (MEMORY K-137). A mutation of TanStack Query keeps what it was called with
 * as long as its page is in the document, so it never gets the secret itself.
 */
import {
  useMutation,
  type MutateOptions,
  type UseMutationOptions,
} from "@tanstack/react-query";
import { useCallback } from "react";

/** Gives the secret one time; then nothing holds it any more. */
type SecretReader<Secrets> = () => Secrets;

/**
 * Put a secret into a reader that works one time.
 *
 * @param secrets - What the request sends.
 * @returns The reader. Its second call throws, so a retry never sends an
 *   empty request.
 */
function buildSecretReader<Secrets>(secrets: Secrets): SecretReader<Secrets> {
  let unreadSecrets: { value: Secrets } | null = { value: secrets };
  return () => {
    if (unreadSecrets === null) {
      throw new Error("The secret of this request was already sent.");
    }
    const { value } = unreadSecrets;
    unreadSecrets = null;
    return value;
  };
}

/**
 * Give a mutation whose secret is only in the running request. It is used
 * like `useMutation`, but `variables` holds no value and there is no retry.
 *
 * @param sendSecrets - Sends the request. What it returns stays in the cache,
 *   so it never returns a secret.
 * @param options - `onSuccess` of the mutation, if needed.
 * @returns The mutation; `mutate` takes the secret.
 */
export function useSecretMutation<Secrets, Data>(
  sendSecrets: (secrets: Secrets) => Promise<Data>,
  options?: Pick<
    UseMutationOptions<Data, Error, SecretReader<Secrets>>,
    "onSuccess"
  >,
) {
  const mutation = useMutation({
    ...options,
    retry: false,
    mutationFn: (readSecrets: SecretReader<Secrets>) =>
      sendSecrets(readSecrets()),
  });
  const { mutate: startMutation } = mutation;
  const mutate = useCallback(
    (
      secrets: Secrets,
      mutateOptions?: MutateOptions<Data, Error, SecretReader<Secrets>>,
    ) => startMutation(buildSecretReader(secrets), mutateOptions),
    [startMutation],
  );
  return { ...mutation, mutate };
}

/** What {@link useSecretMutation} gives, for a component that gets it. */
export type SecretMutation<Secrets, Data> = ReturnType<
  typeof useSecretMutation<Secrets, Data>
>;
