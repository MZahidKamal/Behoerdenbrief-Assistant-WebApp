/**
 * Unit tests for the phone and email links of a case (SCREENS S-09; PRD
 * C-03). The values are printed text of a letter, so anything can stand in
 * them.
 */
import { describe, expect, it } from "vitest";

import {
  getEmailLinkAddress,
  getPhoneLinkAddress,
} from "@/features/cases/case-contact-links";

describe("getPhoneLinkAddress", () => {
  it.each([
    ["040 1234 0", "tel:04012340"],
    ["040/12340", "tel:04012340"],
    ["(040) 1234-0", "tel:04012340"],
    ["040 / 12 34 – 0", "tel:04012340"],
    ["040.1234.0", "tel:04012340"],
    ["+49 40 1234-0", "tel:+494012340"],
    // The zero in brackets is not dialled after the country code.
    ["+49 (0)40 1234-0", "tel:+494012340"],
    ["+49 (0) 40 / 1234-0", "tel:+494012340"],
    ["0049 40 12340", "tel:00494012340"],
    ["040\u00a01234\u202f0", "tel:04012340"],
    ["115", "tel:115"],
  ])("test_phone_link_has_a_clean_number [%s]", (phone, linkAddress) => {
    expect(getPhoneLinkAddress(phone)).toBe(linkAddress);
  });

  it.each([
    ["words", "040 1234 0 (kostenfrei)"],
    ["two numbers with a word", "040 1234 oder 040 5678"],
    ["two numbers with a comma", "040 1234, 040 5678"],
    ["two numbers with a slash", "040 1234 / 040 5678"],
    ["two extensions", "040 1234-10/-20"],
    ["two lines", "040 1234\n040 5678"],
    ["a code of the phone", "*21*0401234#"],
    ["a plus in the middle", "040+1234"],
    ["two plus signs", "++49401234"],
    ["a second parameter", "0401234;ext=5"],
    ["a script address", "javascript:alert(1)"],
    ["Bengali digits", "০৪০ ১২৩৪"],
    ["too few digits", "12"],
    ["too many digits", "0401234567890123"],
    ["no digit", "-"],
    ["nothing", ""],
  ])("test_phone_stays_a_text_with [%s]", (_reason, phone) => {
    expect(getPhoneLinkAddress(phone)).toBeNull();
  });
});

describe("getEmailLinkAddress", () => {
  it.each([
    ["service@kasse.example", "mailto:service@kasse.example"],
    ["max.muster+akte@kasse.example", "mailto:max.muster%2Bakte@kasse.example"],
    // Signs that are allowed before the "@" but have a meaning in a link.
    ["a?subject=x@kasse.example", "mailto:a%3Fsubject%3Dx@kasse.example"],
    ["a&cc=b@kasse.example", "mailto:a%26cc%3Db@kasse.example"],
    ["a%2Cb@kasse.example", "mailto:a%252Cb@kasse.example"],
    ["post@behörde.example", "mailto:post@beh%C3%B6rde.example"],
  ])("test_email_link_is_encoded [%s]", (email, linkAddress) => {
    expect(getEmailLinkAddress(email)).toBe(linkAddress);
  });

  it.each([
    ["a second receiver", "a@kasse.example,b@andere.example"],
    ["a second receiver with a semicolon", "a@kasse.example;b@andere.example"],
    ["a comma before the sign", "b,a@kasse.example"],
    ["a subject after the domain", "a@kasse.example?subject=x"],
    ["a line break", "a@kasse.example\nBcc: b@andere.example"],
    ["a name", "Service <a@kasse.example>"],
    ["no domain", "a@"],
    ["no sign", "kasse.example"],
    ["half of a character", "a\ud800@kasse.example"],
    ["nothing", ""],
  ])("test_email_stays_a_text_with [%s]", (_reason, email) => {
    expect(getEmailLinkAddress(email)).toBeNull();
  });
});
