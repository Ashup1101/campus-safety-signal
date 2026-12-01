// The one Card look (v20). Default holds primary content; calm is an outlined, quieter card for
// secondary information; live is for a live alert and always carries the crimson/cream stripe and
// the word "Live", so it never depends on colour alone (frontend.md). Pure, so node --test checks it.

export type CardVariant = "default" | "calm" | "live";

export interface CardLook {
  container: string;
  body: string;
  stripe: boolean;
  liveWord: "Live" | null;
}

const CONTAINER: Record<CardVariant, string> = {
  default: "rounded-card bg-card dark:bg-card-dark",
  calm: "rounded-card border border-border dark:border-border-dark",
  live: "overflow-hidden rounded-card border",
};

export function cardStyle(variant: CardVariant): CardLook {
  const live = variant === "live";
  return { container: CONTAINER[variant], body: "p-4", stripe: live, liveWord: live ? "Live" : null };
}
