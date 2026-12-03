import { X } from "lucide-react-native";
import { useEffect, useRef, useState, type ComponentRef, type ReactNode } from "react";
import { AccessibilityInfo, Modal, Pressable, ScrollView, Text, View, findNodeHandle } from "react-native";
import { useReducedMotion } from "react-native-reanimated";
import { motionFor } from "../motion";
import { SafeAreaProvider, SafeAreaView } from "react-native-safe-area-context";
import { useCampus } from "../client";
import { weatherWords, type AlertThread, type SegmentFeature } from "../shared/api";
import tokens from "../shared/tokens.json";
import { ThreadCard } from "./AlertCard";
import { EmergencyContacts } from "./EmergencyContacts";
import { pressed, ui } from "./ui";
import { WhatToDo, WhatToDoButton } from "./WhatToDo";

/** Alert messages already shown in a pop-up while the app runs (survives leaving the home;
 * cleared on sign-out, so another account on this phone gets its own pop-up). */
export const shownAlerts = new Set<string>();

// The live alert, full screen: the official words exactly as sent, the area, the times, check-in
// (students), notes from students nearby right under it (students may add one; parents read), call
// buttons and What to do. Opens on a new live alert and when the app opens during
// one; Close returns to the home, where the card stays.
export function AlertPopup({
  thread,
  dark,
  features,
  onClose,
  notes,
  children,
}: {
  thread: AlertThread | null;
  dark: boolean;
  features?: SegmentFeature[];
  onClose: () => void;
  notes?: ReactNode; // LiveFeed for this thread: notes and comments, with the usual guardrails
  children?: ReactNode; // inside the card: the student's check-in buttons
}) {
  const [guide, setGuide] = useState(false);
  const campus = useCampus();
  const reduce = useReducedMotion(); // Reduce Motion: the sheet fades in instead of sliding
  const heading = useRef<ComponentRef<typeof Text>>(null);
  const open = thread !== null;
  useEffect(() => {
    if (!open) return;
    setGuide(false);
    // VoiceOver starts on the alert, not on whatever was focused on the home.
    const timer = setTimeout(() => {
      const node = heading.current && findNodeHandle(heading.current);
      if (node) AccessibilityInfo.setAccessibilityFocus(node);
    }, 400);
    return () => clearTimeout(timer);
  }, [open, thread?.latest.id]);
  const muted = dark ? "#c9bba9" : "#5c4f4a";
  return (
    <Modal visible={open} animationType={motionFor(reduce).sheet} presentationStyle="fullScreen" onRequestClose={onClose}>
      {/* A full-screen Modal is its own native window: the app's provider reports zero insets here,
          so the header slid under the status bar and the camera. Measure this window instead. */}
      <SafeAreaProvider>
        <SafeAreaView className="flex-1 bg-background dark:bg-background-dark" edges={["top", "bottom"]}>
          <View className="flex-row items-center px-4 pb-2 pt-1">
            <View className="flex-1">
              <Text ref={heading} accessibilityRole="header" className={ui.title}>
                {thread ? (weatherWords(thread, campus.timezone)?.title ?? tokens.alert[thread.tone].label) : ""}
              </Text>
              {thread && (
                <Text className="mt-0.5 text-sm text-muted-foreground dark:text-muted-foreground-dark">
                  {thread.closed ? "This one is over." : thread.live ? "Happening now. Read the official words first." : "No update for a while."}
                </Text>
              )}
            </View>
            <Pressable accessibilityRole="button" accessibilityLabel="Close" onPress={onClose} hitSlop={8} className="min-h-11 min-w-11 items-center justify-center">
              <X size={22} color={muted} />
            </Pressable>
          </View>
          {/* The page lifts above the keyboard, so a student always sees what they type. */}
          <ScrollView contentContainerClassName="px-4 pb-10" automaticallyAdjustKeyboardInsets keyboardShouldPersistTaps="handled">
            {guide ? (
              <WhatToDo dark={dark} onBack={() => setGuide(false)} />
            ) : (
              thread && (
                <>
                  <ThreadCard thread={thread} dark={dark} features={features}>
                    {children}
                  </ThreadCard>
                  {notes && (
                    <>
                      <View className="mb-2 mt-6 flex-row items-center gap-2">
                        <Text accessibilityRole="header" className="text-section text-foreground dark:text-foreground-dark">
                          Live from students nearby
                        </Text>
                        <View className="rounded-full border border-border px-2 py-0.5 dark:border-border-dark">
                          <Text className="text-xs text-muted-foreground dark:text-muted-foreground-dark">Unverified</Text>
                        </View>
                      </View>
                      <View className="rounded-card bg-card px-4 dark:bg-card-dark">{notes}</View>
                    </>
                  )}
                  <Text accessibilityRole="header" className={ui.section}>
                    Get help
                  </Text>
                  <EmergencyContacts dark={dark} />
                  <WhatToDoButton dark={dark} onPress={() => setGuide(true)} />
                </>
              )
            )}
            <Pressable
              accessibilityRole="button"
              onPress={onClose}
              style={pressed}
              className="mt-6 min-h-12 items-center justify-center rounded-full bg-muted dark:bg-muted-dark"
            >
              <Text className="text-base font-medium text-foreground dark:text-foreground-dark">Close</Text>
            </Pressable>
          </ScrollView>
        </SafeAreaView>
      </SafeAreaProvider>
    </Modal>
  );
}
