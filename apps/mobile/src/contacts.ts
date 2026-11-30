// The call buttons: 911 first, then the campus's own numbers from its config. Each opens the phone
// app with a tel: link; VoiceOver reads the number digit by digit. Pure, so node --test checks it.
import type { Campus } from "./shared/campus";

export interface CallButton {
  label: string; // "Call 911", "Call IUPD"
  number: string; // as shown: "812-855-4111"
  url: string; // tel:8128554111
  spoken: string; // "Call IUPD, 8 1 2, 8 5 5, 4 1 1 1"
}

const digitsOf = (tel: string) => tel.replace(/[^0-9+]/g, "");

function spokenNumber(tel: string): string {
  return tel
    .split(/[\s()-]+/)
    .filter(Boolean)
    .map((group) => group.split("").join(" "))
    .join(", ");
}

export function callButtons(campus: Pick<Campus, "contacts">): CallButton[] {
  const own = campus.contacts.filter((c) => digitsOf(c.tel) !== "911");
  return [{ label: "911", tel: "911" }, ...own].map((c) => ({
    label: `Call ${c.label}`,
    number: c.tel,
    url: `tel:${digitsOf(c.tel)}`,
    spoken: c.tel === "911" ? "Call 911" : `Call ${c.label}, ${spokenNumber(c.tel)}`,
  }));
}
