// Screen title, section title, card and note classes on the v20 type scale (tokens.json "type").
// System fonts; weight and size carry the hierarchy, not color.
export const ui = {
  title: "text-title text-foreground dark:text-foreground-dark",
  section: "mb-2 mt-6 text-section text-foreground dark:text-foreground-dark",
  card: "mt-3 rounded-card bg-card p-4 dark:bg-card-dark",
  note: "text-sm leading-5 text-muted-foreground dark:text-muted-foreground-dark",
} as const;

/** Pressed look for Pressable: dims slightly, like iOS list rows and buttons. */
export const pressed = ({ pressed: down }: { pressed: boolean }) => ({ opacity: down ? 0.6 : 1 });
