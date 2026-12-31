/**
 * Safe link addresses for the phone number and the email address of a case
 * (SCREENS S-09; PRD C-03). Both are printed text of a letter, so anything
 * can stand in them. A value that is not clearly one number or one address
 * gets no link and stays a text.
 */

// The zero in brackets is only dialled inside the country: "+49 (0)40 …".
const countryCodeWithZeroPattern = /^((?:\+|00)\d{1,3}\s?)\(0\)/;

// Signs that only group the digits. A line break is not one of them, because
// two lines can be two numbers.
const phoneSeparatorPattern = /[ \u00a0\u2009\u202f().\-–]/g;

// A German area code, such as 040 or +4940. Only after it is a slash a
// separator; anywhere else it stands between two numbers.
const areaCodePattern = /^(?:0|\+49|0049)[1-9]\d{1,3}$/;

// From 115, the short number of the authorities, to the longest number that
// exists (15 digits).
const dialledNumberPattern = /^\+?\d{3,15}$/;

// One plain address: no space, no list, no name in front of it, and no sign
// that is invisible or only half of a character.
const plainEmailPattern =
  /^([^\s@,;:<>()[\]\\"\p{C}]+)@([\p{L}\p{N}-]+(?:\.[\p{L}\p{N}-]+)+)$/u;

/** Take the signs away that only group the digits. */
function removePhoneSeparators(phoneText: string): string {
  return phoneText.replace(phoneSeparatorPattern, "");
}

/**
 * Give the link address of a printed phone number.
 *
 * @param phone - The phone number as the letter prints it.
 * @returns The `tel:` address, or null when no clean number remains.
 */
export function getPhoneLinkAddress(phone: string): string | null {
  const phoneText = phone.trim().replace(countryCodeWithZeroPattern, "$1");

  // One slash after the area code is fine: "040/1234". "040 1234 / 1235" or
  // "040 1234 / 040 5678" would become one long wrong number.
  const [firstPart, ...otherParts] = phoneText
    .split("/")
    .map(removePhoneSeparators);
  const hasSlashAfterAreaCode =
    otherParts.length === 1 &&
    areaCodePattern.test(firstPart) &&
    !otherParts[0].startsWith("0");
  if (otherParts.length > 0 && !hasSlashAfterAreaCode) {
    return null;
  }

  const dialledNumber = firstPart + otherParts.join("");
  return dialledNumberPattern.test(dialledNumber)
    ? `tel:${dialledNumber}`
    : null;
}

/**
 * Give the link address of a printed email address. Both parts are encoded,
 * so no value can add a subject or a second receiver.
 *
 * @param email - The email address as the letter prints it.
 * @returns The `mailto:` address, or null when it is not one plain address.
 */
export function getEmailLinkAddress(email: string): string | null {
  const addressParts = plainEmailPattern.exec(email);
  if (addressParts === null) {
    return null;
  }
  const [, localPart, domain] = addressParts;
  return `mailto:${encodeURIComponent(localPart)}@${encodeURIComponent(domain)}`;
}
