/**
 * WCAG 2.2 contrast ratio of two colours, for the token tests of
 * app/globals.css (UI_DESIGN §3, §12).
 */

// Relative luminance of one sRGB channel value from 0 to 255 (WCAG 2.2).
function calculateChannelLuminance(channelValue: number): number {
  const channelShare = channelValue / 255;
  return channelShare <= 0.04045
    ? channelShare / 12.92
    : ((channelShare + 0.055) / 1.055) ** 2.4;
}

// Relative luminance of a colour written as "#RRGGBB" (WCAG 2.2).
function calculateRelativeLuminance(hexColour: string): number {
  const red = Number.parseInt(hexColour.slice(1, 3), 16);
  const green = Number.parseInt(hexColour.slice(3, 5), 16);
  const blue = Number.parseInt(hexColour.slice(5, 7), 16);
  return (
    0.2126 * calculateChannelLuminance(red) +
    0.7152 * calculateChannelLuminance(green) +
    0.0722 * calculateChannelLuminance(blue)
  );
}

/**
 * Contrast ratio of two "#RRGGBB" colours, from 1 to 21 (WCAG 2.2).
 * The order of the two colours does not matter.
 */
export function calculateContrastRatio(
  firstHexColour: string,
  secondHexColour: string,
): number {
  const firstLuminance = calculateRelativeLuminance(firstHexColour);
  const secondLuminance = calculateRelativeLuminance(secondHexColour);
  const lighterLuminance = Math.max(firstLuminance, secondLuminance);
  const darkerLuminance = Math.min(firstLuminance, secondLuminance);
  return (lighterLuminance + 0.05) / (darkerLuminance + 0.05);
}
