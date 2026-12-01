// The one Button look (v20): which classes a variant and size get. Pure, so node --test checks it.
// Danger is a crimson outline, not red: red is kept for live official alerts (frontend.md).

export type ButtonVariant = "primary" | "secondary" | "quiet" | "danger";
export type ButtonSize = "sm" | "md" | "lg";

export interface ButtonLook {
  container: string;
  text: string;
  pressable: boolean;
}

const GROUND: Record<ButtonVariant, string> = {
  primary: "bg-primary dark:bg-primary-dark",
  secondary: "bg-muted dark:bg-muted-dark",
  quiet: "border border-border bg-card dark:border-border-dark dark:bg-card-dark",
  danger: "border border-primary bg-card dark:border-primary-dark dark:bg-card-dark",
};

const INK: Record<ButtonVariant, string> = {
  primary: "text-primary-foreground dark:text-primary-foreground-dark",
  secondary: "text-foreground dark:text-foreground-dark",
  quiet: "text-foreground dark:text-foreground-dark",
  danger: "text-primary dark:text-primary-dark",
};

// min-h-11 is 44 pt, Apple's smallest comfortable touch target.
const SIZE: Record<ButtonSize, { box: string; type: string }> = {
  sm: { box: "min-h-11 px-4", type: "text-label" },
  md: { box: "min-h-12 px-5", type: "text-label" },
  lg: { box: "min-h-14 px-6", type: "text-body font-semibold" },
};

export function buttonStyle({
  variant = "primary",
  size = "md",
  disabled = false,
  loading = false,
  full = false,
}: {
  variant?: ButtonVariant;
  size?: ButtonSize;
  disabled?: boolean;
  loading?: boolean;
  full?: boolean;
}): ButtonLook {
  const off = disabled || loading;
  const container = [
    "flex-row items-center justify-center gap-2 rounded-pill",
    GROUND[variant],
    SIZE[size].box,
    full ? "self-stretch" : "",
    off ? "opacity-50" : "",
  ]
    .filter(Boolean)
    .join(" ");
  return { container, text: `${SIZE[size].type} ${INK[variant]}`, pressable: !off };
}
