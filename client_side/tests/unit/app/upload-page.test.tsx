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
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import UploadPage, { instant } from "@/app/(user)/upload/page";
import {
  letterUploadStore,
  type LetterConnection,
} from "@/features/letters/letter-upload-store";
import { ownAccountQueryKey } from "@/features/users/hooks/useOwnAccount";
import { ApiError, UploadResultUnknownError } from "@/lib/api";
import bengaliMessages from "@/messages/bn.json";
import englishMessages from "@/messages/en.json";
import { buildApiError } from "@/tests/support/api-error";
import { buildFile, fileStarts } from "@/tests/support/letter-files";
import { buildOwnAccount } from "@/tests/support/own-account";

// The mock is created before vi.mock runs, so the factory can use it.
const { fakeConnection } = vi.hoisted(() => ({
  fakeConnection: {
    readNewestLetter: vi.fn(),
    uploadFiles: vi.fn(),
    onArrived: vi.fn(),
  },
}));

vi.mock("@/features/letters/letter-connection", () => ({
  createLetterConnection: () => fakeConnection,
}));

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

/** A button of the page by its English name. */
function getButton(name: string): HTMLElement {
  return screen.getByRole("button", { name });
}

/** The text for screen readers about the list or about the sending. */
function getStatus(name: "list" | "send"): Element {
  return document.querySelector(
    `[data-slot='letter-${name}-status']`,
  ) as Element;
}

/** Click "Send" and wait until the store has worked on it. */
async function clickSend(): Promise<void> {
  await act(async () => {
    fireEvent.click(getButton("Send"));
    await vi.advanceTimersByTimeAsync(0);
  });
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
    expect(getStatus("list").textContent).toBe(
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
    expect(getStatus("list").textContent).toBe(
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
    expect(getStatus("list").textContent).toBe(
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

describe("sending the letter", () => {
  type UploadEvents = Parameters<LetterConnection["uploadFiles"]>[1];
  let uploadEvents: UploadEvents;
  let finishUpload: (letter: { transaction_number: string }) => void;
  let failUpload: (error: unknown) => void;

  beforeEach(async () => {
    fakeConnection.readNewestLetter.mockReset().mockResolvedValue(null);
    fakeConnection.onArrived.mockReset();
    fakeConnection.uploadFiles
      .mockReset()
      .mockImplementation((_files: Blob[], events: UploadEvents) => {
        uploadEvents = events;
        return new Promise((resolve, reject) => {
          finishUpload = resolve;
          failUpload = reject;
          events.signal.addEventListener("abort", () => {
            reject(events.signal.reason);
          });
        });
      });
    renderPage();
    // PDF files go out unchanged; jsdom cannot draw a photo.
    await chooseFiles([
      buildFile("a.pdf", fileStarts.pdf),
      buildFile("b.pdf", fileStarts.pdf),
    ]);
    vi.useFakeTimers();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  /** Let the running upload fail and show the message. */
  async function letUploadFail(error: unknown): Promise<void> {
    await act(async () => {
      failUpload(error);
      await vi.advanceTimersByTimeAsync(0);
    });
  }

  /** Let time pass, so the app looks for the letter. */
  async function letTimePass(milliseconds: number): Promise<void> {
    await act(async () => {
      await vi.advanceTimersByTimeAsync(milliseconds);
    });
  }

  it("test_progress_locks_the_page_until_the_letter_has_arrived", async () => {
    getButton("Send").focus();
    await clickSend();

    expect(getStatus("send").textContent).toBe(texts.sendingStatus);
    expect(getButton("Send").getAttribute("aria-busy")).toBe("true");
    for (const name of [
      "Remove file 1",
      "Move file 1 down",
      "Move file 2 up",
      texts.chooseFilesButton,
      texts.takePhotoButton,
    ]) {
      expect(getButton(name).hasAttribute("disabled"), name).toBe(true);
    }

    act(() => {
      uploadEvents.onProgress(0.459);
    });
    expect(
      screen
        .getByRole("progressbar", { name: "Sent: 45 %" })
        .getAttribute("aria-valuenow"),
    ).toBe("45");

    // All bytes are sent: the upload cannot be stopped any more.
    act(() => {
      uploadEvents.onBodySent();
    });
    expect(getStatus("send").textContent).toBe(texts.waitingStatus);
    expect(screen.queryByRole("button", { name: "Stop sending" })).toBeNull();
    expect(document.activeElement).toBe(getButton("Send"));

    await act(async () => {
      finishUpload({ transaction_number: "V-2026-000123" });
    });
    const arrivedTitle = screen.getByRole("heading", {
      name: texts.arrivedTitle,
    });
    expect(document.activeElement).toBe(arrivedTitle);
    expect(screen.queryByText("Letter number: V-2026-000123")).not.toBeNull();
    expect(getListedNames()).toEqual([]);
    expect(document.querySelector("main a, section a")).toBeNull();

    fireEvent.click(getButton(texts.nextLetterButton));
    expect(document.activeElement).toBe(
      screen.getByRole("heading", { name: texts.addTitle }),
    );
    expect(getButton("Send").hasAttribute("disabled")).toBe(true);
  });

  it("test_refused_file_stays_marked_when_the_order_changes", async () => {
    await clickSend();
    await letUploadFail(
      new ApiError({
        status: 422,
        code: "invalid_pdf",
        title: "Invalid PDF",
        detail: null,
        instance: null,
        fieldErrors: [],
        filePosition: 1,
      }),
    );
    const errorText = englishMessages.errors.invalid_pdf;
    const getMarkedNames = () =>
      screen
        .getAllByRole("listitem")
        .filter((item) => item.querySelector("[data-slot='letter-file-error']"))
        .map((item) => item.querySelector("bdi")?.textContent);

    expect(screen.getByRole("alert").textContent).toBe(
      `${texts.problemTitle}File 2: ${errorText}`,
    );
    expect(getMarkedNames()).toEqual(["b.pdf"]);

    fireEvent.click(getButton("Move file 2 up"));
    expect(getMarkedNames()).toEqual(["b.pdf"]);
    expect(screen.getByRole("alert").textContent).toContain("File 1:");

    fireEvent.click(getButton("Remove file 1"));
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it.each([
    ["transaction_limit_reached", 403, texts.limitTitle, true],
    ["account_read_only", 403, texts.problemTitle, true],
    ["service_unavailable", 503, texts.problemTitle, false],
    ["request_timeout", 400, texts.problemTitle, false],
    ["request_too_large", 413, texts.problemTitle, false],
  ] as const)(
    "test_%s_shows_its_text_and_keeps_all_files",
    async (code, status, title, hasPlanLink) => {
      await clickSend();
      await letUploadFail(buildApiError(status, code));

      const alert = screen.getByRole("alert");
      expect(alert.textContent).toContain(title);
      expect(alert.textContent).toContain(englishMessages.errors[code]);
      expect(
        within(alert).queryByRole("link")?.getAttribute("href") ?? null,
      ).toBe(hasPlanLink ? "/subscription" : null);
      expect(getListedNames()).toEqual(["a.pdf", "b.pdf"]);
      expect(getButton("Send").hasAttribute("disabled")).toBe(false);
    },
  );

  it("test_rate_limited_says_that_another_upload_may_run", async () => {
    await clickSend();
    await letUploadFail(buildApiError(429, "rate_limited"));

    expect(screen.getByRole("alert").textContent).toContain(
      texts.uploadRunningText,
    );
  });

  it("test_same_problem_makes_a_new_alert_each_time", async () => {
    await clickSend();
    await letUploadFail(buildApiError(429, "rate_limited"));
    const firstAlert = screen.getByRole("alert");

    await clickSend();
    expect(screen.queryByRole("alert")).toBeNull();
    await letUploadFail(buildApiError(429, "rate_limited"));

    expect(screen.getByRole("alert")).not.toBe(firstAlert);
  });

  it("test_lost_letter_can_be_sent_again_only_after_the_check", async () => {
    await clickSend();
    await letUploadFail(new UploadResultUnknownError());

    expect(getStatus("send").textContent).toBe(texts.checkingStatus);
    expect(getButton("Send").getAttribute("aria-busy")).toBe("true");

    await letTimePass(10_000);
    expect(screen.getByRole("alert").textContent).toBe(
      `${texts.notArrivedTitle}${texts.notArrivedText}`,
    );
    expect(getStatus("send").textContent).toBe("");
    expect(getButton("Send").getAttribute("aria-busy")).toBeNull();
  });

  it("test_unknown_result_offers_only_another_check", async () => {
    await clickSend();
    fakeConnection.readNewestLetter.mockRejectedValue(
      buildApiError(0, "network_error"),
    );
    await letUploadFail(new UploadResultUnknownError());
    await letTimePass(10_000);

    expect(screen.getByRole("alert").textContent).toContain(
      texts.arrivalUnknownText,
    );
    expect(getButton("Send").hasAttribute("disabled")).toBe(true);
    const checkButton = getButton(texts.checkAgainButton);
    expect(document.activeElement).toBe(checkButton);

    fakeConnection.readNewestLetter.mockResolvedValue({
      id: "new-letter",
      transaction_number: "V-2026-000124",
      created_at: "2026-12-25T10:00:00Z",
    });
    fireEvent.click(checkButton);
    expect(document.activeElement).toBe(getButton("Send"));
    expect(getStatus("send").textContent).toBe(texts.checkingStatus);
    await letTimePass(0);
    expect(screen.queryByText("Letter number: V-2026-000124")).not.toBeNull();
  });

  it("test_stop_button_stops_and_says_what_happens", async () => {
    await clickSend();
    const stopButton = getButton(texts.stopButton);
    stopButton.focus();

    await act(async () => {
      fireEvent.click(stopButton);
    });

    expect(uploadEvents.signal.aborted).toBe(true);
    expect(getStatus("send").textContent).toBe(texts.checkingAfterStopStatus);
    expect(document.activeElement).toBe(getButton("Send"));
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

    // Also with files from the time before.
    await act(async () => {
      await letterUploadStore.addFiles(buildPhotos("a"));
    });
    expect(getButton("Send").hasAttribute("disabled")).toBe(true);
  });
});
