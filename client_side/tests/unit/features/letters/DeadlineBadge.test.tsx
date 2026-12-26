/** Component tests for the deadline badge (PRD E-07, UI_DESIGN §3.3). */
import { act, render } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { DeadlineBadge } from "@/features/letters/components/DeadlineBadge";
import bengaliMessages from "@/messages/bn.json";
import englishMessages from "@/messages/en.json";

const messagesByLocale = { en: englishMessages, bn: bengaliMessages };

/** Render the badge and give it back. */
function renderBadge(deadline: string, locale: "en" | "bn" = "en"): Element {
  const { container } = render(
    <NextIntlClientProvider locale={locale} messages={messagesByLocale[locale]}>
      <DeadlineBadge deadline={deadline} />
    </NextIntlClientProvider>,
  );
  return container.querySelector("[data-slot='badge']") as Element;
}

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date("2027-03-27T12:00:00Z"));
});

afterEach(() => {
  vi.useRealTimers();
});

describe("DeadlineBadge", () => {
  it.each([
    ["2027-03-20", "The deadline has passed · 20.03.2027"],
    ["2027-03-26", "The deadline has passed · 26.03.2027"],
    ["2027-03-27", "Today is the last day · 27.03.2027"],
    ["2027-03-28", "Tomorrow is the last day · 28.03.2027"],
    // The night from 27 to 28 March has only 23 hours.
    ["2027-03-29", "2 days left · 29.03.2027"],
    ["2027-04-06", "10 days left · 06.04.2027"],
  ])("test_deadline_%s_shows_its_text_and_is_amber", (deadline, text) => {
    const badge = renderBadge(deadline);

    expect(badge.textContent).toBe(text);
    expect(badge.getAttribute("data-variant")).toBe("deadline");
  });

  it.each([
    ["2027-03-26", "সময়সীমা পার হয়ে গেছে · 26.03.2027"],
    ["2027-03-27", "আজ শেষ দিন · 27.03.2027"],
    ["2027-03-28", "আগামীকাল শেষ দিন · 28.03.2027"],
    ["2027-04-06", "10 দিন বাকি · 06.04.2027"],
  ])("test_deadline_%s_shows_its_bengali_text", (deadline, text) => {
    expect(renderBadge(deadline, "bn").textContent).toBe(text);
  });

  it("test_day_is_the_day_in_berlin", () => {
    // 23:30 in UTC is already the next day in Berlin.
    vi.setSystemTime(new Date("2027-03-27T23:30:00Z"));

    expect(renderBadge("2027-03-28").textContent).toBe(
      "Today is the last day · 28.03.2027",
    );
  });

  it("test_open_page_changes_the_text_at_midnight_in_berlin", () => {
    vi.setSystemTime(new Date("2027-03-27T22:59:30Z"));
    const badge = renderBadge("2027-03-28");
    expect(badge.textContent).toContain("Tomorrow is the last day");

    act(() => {
      vi.advanceTimersByTime(60_000);
    });

    expect(badge.textContent).toContain("Today is the last day");
  });
});
