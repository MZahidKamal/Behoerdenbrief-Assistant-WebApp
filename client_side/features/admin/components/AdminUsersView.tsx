"use client";

/**
 * The content of the admin users page (SCREENS S-21; PRD AD-08): the search
 * by customer number or email, and one card for each account. Each loaded
 * page writes an audit entry, so the search runs only with the button or the
 * Enter key.
 */
import { useTranslations } from "next-intl";

import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { ErrorSummary } from "@/components/ui/ErrorSummary";
import { Field, FieldMessages } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { getAccountStatusDisplay } from "@/features/admin/admin-list-labels";
import type { AdminUser } from "@/features/admin/admin-list-types";
import {
  AdminListDetail,
  MissingValue,
} from "@/features/admin/components/AdminListDetail";
import { AdminListFrame } from "@/features/admin/components/AdminListFrame";
import { OpenPageContent } from "@/features/admin/components/OpenPageContent";
import { useAdminUserList } from "@/features/admin/hooks/useAdminUserList";
import { getSubscriptionStatusDisplay } from "@/features/billing/subscription-display";
import {
  joinDescriptionIds,
  keepFieldFocusOnMouseDown,
} from "@/lib/form-fields";
import { formatTimeStampAsGermanDate } from "@/lib/german-date";

const searchFieldId = "admin-user-search";
const searchErrorId = `${searchFieldId}-error`;
const searchHintId = `${searchFieldId}-hint`;

/** The search form above the list. */
function UserSearchForm({
  searchForm,
}: {
  searchForm: ReturnType<typeof useAdminUserList>["searchForm"];
}) {
  const translateUsers = useTranslations("adminUsers");
  const translateLists = useTranslations("adminLists");
  const { errorSummaryRef, ...form } = searchForm;

  return (
    // The text can be an email address. The field has no name and the method
    // is not GET, so the browser itself never puts it into the address
    // (SECURITY §15). The spelling check can send a text to another server.
    <form
      role="search"
      noValidate
      method="post"
      onSubmit={(event) => {
        event.preventDefault();
        form.search();
      }}
      className="flex min-w-0 flex-col gap-4"
    >
      {form.isErrorSummaryShown && (
        <ErrorSummary
          ref={errorSummaryRef}
          title={translateLists("errorSummaryTitle")}
          items={[
            {
              targetId: searchFieldId,
              text: translateLists("errorSummaryItem", {
                fieldLabel: translateUsers("searchLabel"),
                errorText: translateUsers("searchLengthText"),
              }),
            },
          ]}
        />
      )}
      <Field>
        <Label htmlFor={searchFieldId}>{translateUsers("searchLabel")}</Label>
        <Input
          id={searchFieldId}
          type="text"
          autoComplete="off"
          autoCapitalize="none"
          spellCheck={false}
          value={form.typedText}
          aria-invalid={form.hasError || undefined}
          aria-describedby={joinDescriptionIds([
            form.hasError && searchErrorId,
            searchHintId,
          ])}
          onChange={(event) => {
            form.changeText(event.target.value);
          }}
          onBlur={form.checkText}
        />
        <FieldMessages
          errorId={searchErrorId}
          errorText={
            form.hasError ? translateUsers("searchLengthText") : undefined
          }
          hintId={searchHintId}
          hintText={translateUsers("searchHint")}
        />
      </Field>
      <Button
        type="submit"
        variant="outline"
        className="self-start"
        onMouseDown={keepFieldFocusOnMouseDown}
      >
        {translateUsers("searchButton")}
      </Button>
    </form>
  );
}

/** One account; the customer number is its title. */
function UserCard({ user }: { user: AdminUser }) {
  const translateUsers = useTranslations("adminUsers");
  const translateSubscription = useTranslations("subscription");
  const accountStatus = getAccountStatusDisplay(user.account_status);
  const subscriptionStatus =
    user.subscription_status === null
      ? null
      : getSubscriptionStatusDisplay({
          subscription_status: user.subscription_status,
          canceled_at: null,
        });
  const fullName = [user.first_name, user.last_name]
    .filter((name) => name !== null)
    .join(" ");

  return (
    <Card>
      <CardContent className="flex min-w-0 flex-col gap-4">
        <h2 className="text-h3 wrap-anywhere text-foreground">
          {user.customer_number}
        </h2>
        <dl className="grid min-w-0 grid-cols-1 gap-3 md:grid-cols-2">
          <AdminListDetail label={translateUsers("emailLabel")}>
            {user.email ?? <MissingValue />}
          </AdminListDetail>
          <AdminListDetail label={translateUsers("nameLabel")}>
            {fullName === "" ? <MissingValue /> : fullName}
          </AdminListDetail>
          <AdminListDetail label={translateUsers("accountStatusLabel")}>
            <Badge variant={accountStatus.badgeVariant}>
              {translateUsers(accountStatus.textKey)}
            </Badge>
          </AdminListDetail>
          <AdminListDetail label={translateUsers("subscriptionStatusLabel")}>
            {subscriptionStatus === null ? (
              translateUsers("neverSubscribed")
            ) : (
              <Badge variant={subscriptionStatus.badgeVariant}>
                {translateSubscription(subscriptionStatus.textKey)}
              </Badge>
            )}
          </AdminListDetail>
          <AdminListDetail label={translateUsers("transactionsLabel")}>
            {user.transaction_count}
          </AdminListDetail>
          <AdminListDetail label={translateUsers("downloadsLabel")}>
            {user.download_count}
          </AdminListDetail>
          <AdminListDetail label={translateUsers("createdLabel")}>
            {formatTimeStampAsGermanDate(user.created_at)}
          </AdminListDetail>
        </dl>
      </CardContent>
    </Card>
  );
}

/** The search and the list. */
function AdminUsersContent() {
  const translateUsers = useTranslations("adminUsers");
  const { list, searchForm } = useAdminUserList();

  return (
    <AdminListFrame
      title={translateUsers("title")}
      introText={translateUsers("introText")}
      emptyText={translateUsers(
        list.filters.searchText === null ? "emptyText" : "emptySearchText",
      )}
      list={list}
      renderCards={(userPage, isBusy) => (
        <ul
          aria-label={translateUsers("listLabel")}
          aria-busy={isBusy || undefined}
          className="flex flex-col gap-4"
        >
          {userPage.items.map((user) => (
            <li key={user.user_id}>
              <UserCard user={user} />
            </li>
          ))}
        </ul>
      )}
    >
      <UserSearchForm searchForm={searchForm} />
    </AdminListFrame>
  );
}

/**
 * The users page. It shows only after AdminRouteGuard let the admin in.
 *
 * @returns The page content; nothing stays when the admin leaves the page.
 */
export function AdminUsersView() {
  return (
    <OpenPageContent>
      <AdminUsersContent />
    </OpenPageContent>
  );
}
