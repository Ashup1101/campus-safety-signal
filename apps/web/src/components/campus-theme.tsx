"use client";

import { useCampus } from "@/lib/client";
import { themeCss } from "@/lib/campus";

/** Puts the campus's brand color on every page (IU's crimson until the campus answers). */
export function CampusTheme() {
  const css = themeCss(useCampus().theme);
  return css ? <style>{css}</style> : null;
}
