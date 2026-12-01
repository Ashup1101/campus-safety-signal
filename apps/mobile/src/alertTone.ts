// An alert tone's colours (v20): the accent draws the border, icon and stripe; labels and the
// "Live" word use the text shade, which passes WCAG AA on the card and on the tone's soft ground
// (tests/test_design_tokens.py). Pure, so node --test checks it.
export interface ToneEntry {
  light: string;
  dark: string;
  softLight: string;
  softDark: string;
  textLight: string;
  textDark: string;
}

export function toneColors(entry: ToneEntry, dark: boolean) {
  return {
    accent: dark ? entry.dark : entry.light,
    soft: dark ? entry.softDark : entry.softLight,
    text: dark ? entry.textDark : entry.textLight,
  };
}
