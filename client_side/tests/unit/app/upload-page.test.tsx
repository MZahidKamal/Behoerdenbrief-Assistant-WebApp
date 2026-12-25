/**
 * Component tests for the upload page `/upload` (SCREENS S-10; PRD U-01 to
 * U-09, B-09): adding, dropping, the list with its focus and texts, and a
 * read-only account. The API client and the login status are fakes.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  act,
  createEvent,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { beforeEach, describe, expect, it, vi } from "vitest";

import UploadPage, { instant } from "@/app/(user)/upload/page";
import { letterUploadStore } from "@/features/letters/letter-upload-store";
import { ownAccountQueryKey } from "@/features/users/hooks/useOwnAccount";
import bengaliMessages from "@/messages/bn.json";
import englishMessages from "@/messages/en.json";
import { buildFile, fileStarts } from "@/tests/support/letter-files";
import { buildOwnAccount } from "@/tests/support/own-account";

vi.mock("@/lib/AuthSessionProvider", () => ({
  useAuthSession: () => ({
    status: "authenticated",
    user: null,
    getAccessToken: async () => "invented-access-token",
  }),
}));

const messagesByLocale = { en: englishMessages, bn: bengaliMessages };
type Locale = keyof typeof messagesByLocale;
const texts = englishMessages.letterUpload;

beforeEach(() => {
  URL.createObjectURL = vi.fn(() => "blob:invented-picture");
  URL.revokeObjectURL = vi.fn();
  letterUploadStore.clear();
});

/** Render the page for an account that is already loaded. */
function renderPage({
  locale = "en" as Locale,
  isReadOnly = false,
}: { locale?: Locale; isReadOnly?: boolean } = {}): HTMLElement {
  const queryClient = new QueryClient();
  queryClient.setQueryData(ownAccountQueryKey, {
    ...buildOwnAccount(),
    is_read_only: isReadOnly,
  });
  const { container } = render(
    <NextIntlClientProvider locale={locale} messages={messagesByLocale[locale]}>
      <QueryClientProvider client={queryClient}>
        <UploadPage />
      </QueryClientProvider>
    </NextIntlClientProvider>,
  );
  return container;
}

/** The hidden field behind "Choose files" or "Take a photo". */
function getFileInput(name: "file" | "photo" = "file"): HTMLInputElement {
  return document.querySelector(
    `[data-slot='letter-${name}-input']`,
  ) as HTMLInputElement;
}

/** Choose files and wait until the list has the expected length. */
async function chooseFiles(
  files: File[],
  expectedEntryCount = files.length,
): Promise<void> {
  fireEvent.change(getFileInput(), { target: { files } });
  await screen.findByRole("heading", {
    name: `Files (${expectedEntryCount} of 10)`,
  });
}

/** Build photos with these names. */
function buildPhotos(...names: string[]): File[] {
  return names.map((name) => buildFile(name, fileStarts.jpeg));
}

/** The names in the list, in their order. */
function getListedNames(): (string | null)[] {
  return Array.from(document.querySelectorAll("li bdi")).map(
    ({ textContent }) => textContent,
  );
}

/** A button of the list by its English name. */
function getButton(name: string): HTMLElement {
  return screen.getByRole("button", { name });
}

describe("upload page", () => {
  it.each(["en", "bn"] as const)(
    "test_page_shows_info_limits_and_tips_in_%s",
    (locale) => {
      renderPage({ locale });

      const pageTexts = messagesByLocale[locale].letterUpload;
      expect(instant).toBe(false);
      expect(screen.getByRole("heading", { level: 1 }).textContent).toBe(
        pageTexts.title,
      );
      for (const text of [
        pageTexts.infoTitle,
        pageTexts.infoText,
        pageTexts.dropText,
        pageTexts.limitsText,
        pageTexts.emptyListText,
        pageTexts.tipFlat,
        pageTexts.tipBright,
        pageTexts.tipWholePage,
      ]) {
        expect(screen.queryByText(text)).not.toBeNull();
      }
    },
  );

  it("test_buttons_open_the_two_file_fields", () => {
    renderPage();
    const photoClick = vi.spyOn(getFileInput("photo"), "click");
    const fileClick = vi.spyOn(getFileInput("file"), "click");

    fireEvent.click(getButton(texts.takePhotoButton));
    expect([photoClick, fileClick].map(({ mock }) => mock.calls.length)).toEqual(
      [1, 0],
    );
    fireEvent.click(getButton(texts.chooseFilesButton));
    expect([photoClick, fileClick].map(({ mock }) => mock.calls.length)).toEqual(
      [1, 1],
    );

    expect(getFileInput("photo").getAttribute("capture")).toBe("environment");
    expect(getFileInput("photo").multiple).toBe(false);
    expect(getFileInput("file").hasAttribute("capture")).toBe(false);
    expect(getFileInput("file").multiple).toBe(true);
  });

  it("test_choosing_files_empties_the_field_and_reads_out_the_number", async () => {
    renderPage();
    const setValue = vi.spyOn(getFileInput(), "value", "set");

    await chooseFiles(buildPhotos("a.jpg", "b.jpg"));

    // Only an empty field reports the same file a second time.
    expect(setValue.mock.calls).toEqual([[""]]);
    expect(getListedNames()).toEqual(["a.jpg", "b.jpg"]);
    expect(screen.getByRole("status").textContent).toBe(
      "New files: 2. The list has 2.",
    );
  });

  it("test_wrong_file_shows_name_and_reason_beside_the_good_one", async () => {
    renderPage();

    await chooseFiles(
      [...buildPhotos("a.jpg"), buildFile("letter.docx", fileStarts.text)],
      1,
    );

    const refusal = screen.getByRole("alert");
    expect(within(refusal).getByRole("listitem").textContent).toBe(
      `letter.docx: ${texts.refusedUnsupportedType}`,
    );
  });

  it("test_same_wrong_file_makes_a_new_alert_each_time", async () => {
    renderPage();
    const wrongFile = buildFile("letter.docx", fileStarts.text);
    fireEvent.change(getFileInput(), { target: { files: [wrongFile] } });
    const firstAlert = await screen.findByRole("alert");

    fireEvent.change(getFileInput(), { target: { files: [wrongFile] } });

    await waitFor(() => {
      expect(screen.getByRole("alert")).not.toBe(firstAlert);
    });
  });

  it("test_picture_pdf_and_broken_picture_show_the_right_preview", async () => {
    renderPage();
    await chooseFiles([
      ...buildPhotos("a.jpg"),
      buildFile("b.pdf", fileStarts.pdf),
    ]);

    const [photoItem, pdfItem] = screen.getAllByRole("listitem");
    expect(within(photoItem).queryByText(texts.pdfHint)).toBeNull();
    expect(within(pdfItem).queryByRole("img")).toBeNull();
    expect(within(pdfItem).queryByText(texts.pdfHint)).not.toBeNull();

    // A browser that cannot show a HEIC photo reports an error.
    fireEvent.error(
      within(photoItem).getByRole("img", { name: "Picture of file 1" }),
    );
    expect(within(photoItem).queryByRole("img")).toBeNull();
    expect(photoItem.querySelector("svg.lucide-image")).not.toBeNull();
  });

  it("test_no_attribute_of_the_page_holds_a_file_name", async () => {
    const container = renderPage();
    await chooseFiles(buildPhotos("tax-office-secret.jpg"));

    const attributeValues = Array.from(container.querySelectorAll("*")).flatMap(
      (element) => Array.from(element.attributes).map(({ value }) => value),
    );
    expect(
      attributeValues.filter((value) => value.includes("tax-office-secret")),
    ).toEqual([]);
  });
});

describe("list of the upload page", () => {
  beforeEach(async () => {
    renderPage();
    await chooseFiles(buildPhotos("a", "b", "c"));
  });

  it("test_moving_keeps_focus_on_the_file_and_reads_out_its_place", () => {
    fireEvent.click(getButton("Move file 3 up"));
    expect(getListedNames()).toEqual(["a", "c", "b"]);
    expect(document.activeElement).toBe(getButton("Move file 2 up"));
    expect(screen.getByRole("status").textContent).toBe(
      "The file is now number 2 of 3.",
    );

    // At the top, "up" is off and the focus goes to "down".
    fireEvent.click(getButton("Move file 2 up"));
    expect(getListedNames()).toEqual(["c", "a", "b"]);
    expect(getButton("Move file 1 up").hasAttribute("disabled")).toBe(true);
    expect(document.activeElement).toBe(getButton("Move file 1 down"));
  });

  it("test_moving_down_to_the_end_puts_focus_on_up", () => {
    fireEvent.click(getButton("Move file 1 down"));
    expect(document.activeElement).toBe(getButton("Move file 2 down"));

    fireEvent.click(getButton("Move file 2 down"));
    expect(getListedNames()).toEqual(["b", "c", "a"]);
    expect(getButton("Move file 3 down").hasAttribute("disabled")).toBe(true);
    expect(document.activeElement).toBe(getButton("Move file 3 up"));
  });

  it("test_removing_moves_focus_to_next_file_then_to_the_title", () => {
    fireEvent.click(getButton("Remove file 2"));
    expect(getListedNames()).toEqual(["a", "c"]);
    expect(document.activeElement).toBe(getButton("Remove file 2"));
    expect(screen.getByRole("status").textContent).toBe(
      "The file was removed. The list has 2.",
    );

    // The last file of the list: the one before it takes the focus.
    fireEvent.click(getButton("Remove file 2"));
    expect(document.activeElement).toBe(getButton("Remove file 1"));

    fireEvent.click(getButton("Remove file 1"));
    expect(document.activeElement).toBe(
      screen.getByRole("heading", { name: "Files (0 of 10)" }),
    );
    expect(screen.queryByText(texts.emptyListText)).not.toBeNull();
  });

  it("test_end_of_the_session_empties_the_shown_list", () => {
    act(() => {
      letterUploadStore.clear();
    });

    expect(getListedNames()).toEqual([]);
  });
});

describe("dropping files", () => {
  /** Drop on an element; gives true when the browser would open the file. */
  function dropFiles(
    target: Element,
    dataTransfer: { types: string[]; files: File[]; dropEffect?: string },
  ): boolean {
    const dragOver = createEvent.dragOver(target, { dataTransfer });
    fireEvent(target, dragOver);
    const drop = createEvent.drop(target, { dataTransfer });
    fireEvent(target, drop);
    return !(dragOver.defaultPrevented && drop.defaultPrevented);
  }

  /** The zone that takes files. */
  function getDropZone(): Element {
    return document.querySelector("[data-slot='letter-drop-zone']") as Element;
  }

  it("test_dropped_files_come_into_the_list", async () => {
    renderPage();
    const dataTransfer = { types: ["Files"], files: buildPhotos("a", "b") };

    expect(dropFiles(getDropZone(), dataTransfer)).toBe(false);

    await screen.findByRole("heading", { name: "Files (2 of 10)" });
  });

  it("test_file_dropped_beside_the_zone_is_ignored_and_not_opened", async () => {
    renderPage();
    const dataTransfer = {
      types: ["Files"],
      files: buildPhotos("a"),
      dropEffect: "copy",
    };

    expect(dropFiles(document.body, dataTransfer)).toBe(false);
    await act(async () => {});

    expect(getListedNames()).toEqual([]);
  });

  it("test_dragged_text_is_left_to_the_browser", () => {
    renderPage();

    expect(
      dropFiles(document.body, { types: ["text/plain"], files: [] }),
    ).toBe(true);
    expect(
      dropFiles(getDropZone(), { types: ["text/plain"], files: [] }),
    ).toBe(true);
  });

  it("test_read_only_account_cannot_choose_or_drop_files", async () => {
    renderPage({ isReadOnly: true });

    expect(getButton(texts.takePhotoButton).hasAttribute("disabled")).toBe(true);
    expect(getButton(texts.chooseFilesButton).hasAttribute("disabled")).toBe(
      true,
    );
    expect(
      dropFiles(getDropZone(), { types: ["Files"], files: buildPhotos("a") }),
    ).toBe(false);
    await act(async () => {});
    expect(getListedNames()).toEqual([]);
  });
});
