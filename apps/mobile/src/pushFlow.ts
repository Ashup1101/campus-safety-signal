// The steps behind "alerts on this phone", with the phone's services passed in so they can be
// tested without a phone (node --test). push.ts wires the real ones. Behaviour is unchanged.

export type PushResult = { on: boolean; note: string | null };

export interface PushSteps {
  consent(granted: boolean): Promise<unknown>;
  permission(): Promise<{ granted: boolean }>;
  address(): Promise<string>; // throws when this phone cannot get a push address (the Simulator)
  register(address: string): Promise<{ ok: boolean; status: number }>;
  unregister(address: string): Promise<unknown>;
  stored(): Promise<string | null>;
  remember(address: string): Promise<void>;
  forget(): Promise<void>;
}

export const NOTES = {
  denied: "Notifications are off for this app. Turn them on in iOS Settings.",
  noAddress:
    "This phone cannot get alerts while the app is closed (the Simulator cannot). Alerts still arrive while the app is open.",
  tooMany: "Up to 5 phones. Turn alerts off on another phone first.",
  failed: "Could not turn alerts on. Try again.",
  on: "Alerts will reach this phone even when the app is closed.",
};

export async function turnOn(steps: PushSteps): Promise<PushResult> {
  await steps.consent(true);
  if (!(await steps.permission()).granted) return { on: false, note: NOTES.denied };
  let address: string;
  try {
    address = await steps.address();
  } catch {
    return { on: false, note: NOTES.noAddress };
  }
  const response = await steps.register(address);
  if (!response.ok) return { on: false, note: response.status === 409 ? NOTES.tooMany : NOTES.failed };
  await steps.remember(address);
  return { on: true, note: NOTES.on };
}

/** Forgets this phone on the server; withdraw=true also withdraws the consent (every phone). */
export async function turnOff(steps: PushSteps, withdraw: boolean): Promise<void> {
  const address = await steps.stored();
  if (address) await steps.unregister(address).catch(() => null);
  await steps.forget();
  if (withdraw) await steps.consent(false).catch(() => null);
}
