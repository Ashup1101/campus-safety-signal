// Alerts on this phone (v14): after the "push" consent the app asks iOS for permission, gets the
// phone's Expo push address and gives it to the server, which deletes it when push is turned off
// or the account is deleted. The address is kept on the phone only to turn push off again.
// The steps live in pushFlow.ts (tested); this file wires the phone's real services.
import * as Notifications from "expo-notifications";
import * as SecureStore from "expo-secure-store";
import { apiSend } from "./client";
import { consentsApi } from "./consents";
import { turnOff, turnOn, type PushResult, type PushSteps } from "./pushFlow";

export type { PushResult };

const KEY = "push_token";
const PROJECT_ID = process.env.EXPO_PUBLIC_EAS_PROJECT_ID; // set for a real phone (owner step)

function steps(session: string): PushSteps {
  return {
    consent: (granted) => consentsApi.choose(session, "push", granted),
    permission: () => Notifications.requestPermissionsAsync(),
    address: async () =>
      (await Notifications.getExpoPushTokenAsync(PROJECT_ID ? { projectId: PROJECT_ID } : undefined)).data,
    register: (address) => apiSend("/api/devices", session, "POST", { expo_token: address, platform: "ios" }),
    unregister: (address) => apiSend("/api/devices", session, "DELETE", { expo_token: address }),
    stored: () => SecureStore.getItemAsync(KEY),
    remember: (address) => SecureStore.setItemAsync(KEY, address),
    forget: () => SecureStore.deleteItemAsync(KEY),
  };
}

export async function turnOnPush(session: string): Promise<PushResult> {
  return turnOn(steps(session));
}

/** Forgets this phone on the server; withdraw=true also withdraws the consent (every phone). */
export async function turnOffPush(session: string, withdraw: boolean): Promise<void> {
  return turnOff(steps(session), withdraw);
}

export async function pushIsOn(): Promise<boolean> {
  return (await SecureStore.getItemAsync(KEY)) !== null;
}
