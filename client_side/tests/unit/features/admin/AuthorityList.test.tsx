/**
 * Component tests for the authority list of the admin authorities page
 * (SCREENS S-17): what each card shows, the buttons and their names, and
 * the saving state. The list reads its texts with next-intl, so each test
 * renders it inside NextIntlClientProvider with the real message files.
 */
import { fireEvent, render, screen, within } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { describe, expect, it, vi } from "vitest";

import {
  AuthorityList,
  getEditButtonId,
  getToggleButtonId,
} from "@/features/admin/components/AuthorityList";
import type { AdminAuthority } from "@/features/admin/authority-types";
import type { SupportedLocale } from "@/i18n/locale-settings";
import bengaliMessages from "@/messages/bn.json";
import englishMessages from "@/messages/en.json";
import { buildAdminAuthority } from "@/tests/support/admin-authority";

// The real message file for each UI language.
const messagesByLocale = { en: englishMessages, bn: bengaliMessages };
const texts = englishMessages.adminAuthorities;
const bengaliTexts = bengaliMessages.adminAuthorities;

const jobcenter = buildAdminAuthority({
  id: "9a1b0000-0000-4000-8000-000000000002",
  display_name: "Jobcenter Frankfurt am Main",
  description: null,
  alternative_names: [],
  is_active: false,
  knowledge_source_count: 8,
  indexed_knowledge_source_count: 6,
});

/**
 * Render the list in one UI language.
 *
 * @param authorities - The authorities to show.
 * @param options - The saving authority and the locale.
 * @returns The two callbacks, as fakes.
 */
function renderAuthorityList(
  authorities: AdminAuthority[],
  options: { savingAuthorityId?: string | null; locale?: SupportedLocale } = {},
) {
  const { savingAuthorityId = null, locale = "en" } = options;
  const onEdit = vi.fn();
  const onToggleActive = vi.fn();
  render(
    <NextIntlClientProvider locale={locale} messages={messagesByLocale[locale]}>
      <AuthorityList
        authorities={authorities}
        savingAuthorityId={savingAuthorityId}
        onEdit={onEdit}
        onToggleActive={onToggleActive}
      />
    </NextIntlClientProvider>,
  );
  return { onEdit, onToggleActive };
}

describe("AuthorityList", () => {
  it("test_list_shows_one_card_for_each_authority_with_its_facts", () => {
    // Act
    renderAuthorityList([buildAdminAuthority(), jobcenter]);

    // Assert
    const list = screen.getByRole("list", { name: texts.listLabel });
    const cards = within(list).getAllByRole("heading", { level: 2 });
    expect(cards.map((card) => card.textContent)).toEqual([
      "Techniker Krankenkasse (TK)",
      "Jobcenter Frankfurt am Main",
    ]);
    expect(screen.getByText("Gesetzliche Krankenkasse")).not.toBeNull();
    expect(screen.getByText("Die Techniker")).not.toBeNull();
    expect(screen.getByText("6 of 8 indexed")).not.toBeNull();
    expect(screen.getByText("0 of 0 indexed")).not.toBeNull();
    expect(screen.getByText(texts.statusActive)).not.toBeNull();
    expect(screen.getByText(texts.statusInactive)).not.toBeNull();
  });

  it("test_list_marks_german_texts_with_lang_de", () => {
    // Act
    renderAuthorityList([buildAdminAuthority()]);

    // Assert
    expect(
      screen
        .getByRole("heading", { level: 2 })
        .getAttribute("lang"),
    ).toBe("de");
    expect(
      screen.getByText("Gesetzliche Krankenkasse").getAttribute("lang"),
    ).toBe("de");
    expect(screen.getByText("Die Techniker").getAttribute("lang")).toBe("de");
  });

  it("test_list_shows_none_when_there_are_no_other_names_or_description", () => {
    // Act
    renderAuthorityList([jobcenter]);

    // Assert
    expect(screen.getByText(texts.noAlternativeNames)).not.toBeNull();
    expect(screen.queryByText("Gesetzliche Krankenkasse")).toBeNull();
  });

  it("test_list_shows_change_date_in_berlin_time", () => {
    // Act: 23:30 UTC on 18 December is 00:30 on 19 December in Berlin.
    renderAuthorityList([
      buildAdminAuthority({ updated_at: "2026-12-18T23:30:00Z" }),
    ]);

    // Assert
    expect(screen.queryByText("19.12.2026")).not.toBeNull();
  });

  it("test_list_shows_bengali_labels_and_keeps_german_names", () => {
    // Act
    renderAuthorityList([buildAdminAuthority()], { locale: "bn" });

    // Assert
    expect(screen.getByText(bengaliTexts.statusLabel)).not.toBeNull();
    expect(screen.getByText(bengaliTexts.statusActive)).not.toBeNull();
    expect(screen.getByText("0টির মধ্যে 0টি ইনডেক্স করা")).not.toBeNull();
    expect(
      screen.getByRole("heading", { level: 2 }).textContent,
    ).toBe("Techniker Krankenkasse (TK)");
  });

  it("test_edit_button_names_its_authority_and_calls_on_edit", () => {
    // Arrange
    const { onEdit } = renderAuthorityList([buildAdminAuthority()]);

    // Act
    fireEvent.click(
      screen.getByRole("button", { name: "Edit Techniker Krankenkasse (TK)" }),
    );

    // Assert
    expect(onEdit).toHaveBeenCalledWith(buildAdminAuthority());
  });

  it("test_toggle_button_deactivates_an_active_authority", () => {
    // Arrange
    const { onToggleActive } = renderAuthorityList([buildAdminAuthority()]);

    // Act
    const toggleButton = screen.getByRole("button", {
      name: "Deactivate Techniker Krankenkasse (TK)",
    });
    fireEvent.click(toggleButton);

    // Assert
    expect(toggleButton.textContent).toBe(texts.deactivateButton);
    expect(onToggleActive).toHaveBeenCalledWith(buildAdminAuthority());
  });

  it("test_toggle_button_activates_an_inactive_authority", () => {
    // Arrange
    const { onToggleActive } = renderAuthorityList([jobcenter]);

    // Act
    const toggleButton = screen.getByRole("button", {
      name: "Activate Jobcenter Frankfurt am Main",
    });
    fireEvent.click(toggleButton);

    // Assert
    expect(toggleButton.textContent).toBe(texts.activateButton);
    expect(onToggleActive).toHaveBeenCalledWith(jobcenter);
  });

  it("test_buttons_have_ids_from_the_authority_id", () => {
    // Act
    renderAuthorityList([jobcenter]);

    // Assert
    expect(document.getElementById(getEditButtonId(jobcenter.id))).not.toBeNull();
    expect(
      document.getElementById(getToggleButtonId(jobcenter.id)),
    ).not.toBeNull();
  });

  it("test_saving_authority_shows_busy_button_and_blocks_other_buttons", () => {
    // Act
    renderAuthorityList([buildAdminAuthority(), jobcenter], {
      savingAuthorityId: jobcenter.id,
    });

    // Assert
    const savingToggle = document.getElementById(getToggleButtonId(jobcenter.id));
    expect(savingToggle?.getAttribute("aria-busy")).toBe("true");
    const otherToggle = document.getElementById(
      getToggleButtonId(buildAdminAuthority().id),
    ) as HTMLButtonElement;
    expect(otherToggle.disabled).toBe(true);
    const editButtons = screen
      .getAllByRole("button", { name: /^Edit / })
      .map((button) => (button as HTMLButtonElement).disabled);
    expect(editButtons).toEqual([true, true]);
  });
});
