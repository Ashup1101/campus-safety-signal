// Cream + crimson, the same values as the web app (apps/web/src/app/globals.css). Colours, the type
// scale (v20), radii and named spacing all come from src/shared/tokens.json, the shared design tokens.
const tokens = require("./src/shared/tokens.json");

const brand = (name) => ({ DEFAULT: tokens.brand[name].light, dark: tokens.brand[name].dark });
const px = (value) => `${value}px`;

/** @type {import('tailwindcss').Config} */
module.exports = {
  content: ["./App.tsx", "./src/**/*.{ts,tsx}"],
  presets: [require("nativewind/preset")],
  theme: {
    extend: {
      colors: {
        background: brand("surface"),
        foreground: brand("ink"),
        card: brand("card"),
        muted: {
          ...brand("mutedSurface"),
          foreground: tokens.brand.muted.light,
          "foreground-dark": tokens.brand.muted.dark,
        },
        border: brand("border"),
        // The campus brand color (CSS variables: IU's in global.css, a campus's set in App.tsx).
        primary: {
          DEFAULT: "var(--color-primary)",
          dark: "var(--color-primary-dark)",
          foreground: tokens.brand.surface.light,
          "foreground-dark": tokens.brand.ink.light,
        },
      },
      // text-title, text-section, text-body, text-label, text-caption, text-figure
      fontSize: Object.fromEntries(
        Object.entries(tokens.type).map(([role, spec]) => [
          role,
          [px(spec.size), { lineHeight: px(spec.line), fontWeight: spec.weight }],
        ]),
      ),
      borderRadius: {
        xl: "1.25rem",
        card: px(tokens.radius.card),
        field: px(tokens.radius.field),
        pill: px(tokens.radius.pill),
      },
      // Named steps for screen edges and stacks; the numeric 4 px scale stays as it is.
      spacing: { gutter: px(tokens.space.lg), stack: px(tokens.space.md), section: px(tokens.space.xl) },
    },
  },
};
