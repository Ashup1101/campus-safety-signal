import { ChevronLeft, ChevronRight, ExternalLink, LifeBuoy, X } from "lucide-react-native";
import { useState } from "react";
import { Linking, Modal, Pressable, ScrollView, Text, View } from "react-native";
import { useReducedMotion } from "react-native-reanimated";
import { motionFor } from "../motion";
import { SafeAreaView } from "react-native-safe-area-context";
import { FIRST_STEP, GUIDANCE, type GuidanceTopic } from "../shared/guidance";
import { pressed, ui } from "./ui";

const MUTED = (dark: boolean) => (dark ? "#c9bba9" : "#5c4f4a");

// "What to do": fixed, sourced steps (no AI, nothing generated). A list of situations; each opens
// numbered steps and the official page they follow. Used in a sheet and inside the alert pop-up.
export function WhatToDo({ dark, onBack }: { dark: boolean; onBack?: () => void }) {
  const [topic, setTopic] = useState<GuidanceTopic | null>(null);
  const back = topic ? () => setTopic(null) : onBack;
  return (
    <View>
      {back && (
        <Pressable
          accessibilityRole="button"
          accessibilityLabel={topic ? "Back to situations" : "Back"}
          onPress={back}
          hitSlop={8}
          style={pressed}
          className="min-h-11 flex-row items-center self-start"
        >
          <ChevronLeft size={18} color={MUTED(dark)} />
          <Text className="text-base text-foreground dark:text-foreground-dark">Back</Text>
        </Pressable>
      )}
      <View accessibilityRole="alert" className="mt-2 rounded-2xl bg-muted p-4 dark:bg-muted-dark">
        <Text className="text-base font-semibold text-foreground dark:text-foreground-dark">{FIRST_STEP}</Text>
      </View>
      {topic ? (
        <View>
          <Text accessibilityRole="header" className={ui.section}>
            {topic.title}
          </Text>
          {topic.steps.map((step, i) => (
            <View key={step} className="mt-3 flex-row">
              <Text className="w-7 text-base font-semibold text-foreground dark:text-foreground-dark">{i + 1}.</Text>
              <Text className="flex-1 text-base leading-6 text-foreground dark:text-foreground-dark">{step}</Text>
            </View>
          ))}
          <Pressable
            accessibilityRole="link"
            accessibilityHint="Opens the official page in the browser"
            onPress={() => Linking.openURL(topic.source.url).catch(() => {})}
            style={pressed}
            className="mt-5 min-h-11 flex-row items-center"
          >
            <ExternalLink size={14} color={MUTED(dark)} />
            <Text className="ml-2 flex-1 text-sm text-muted-foreground underline dark:text-muted-foreground-dark">
              Source: {topic.source.label}
            </Text>
          </Pressable>
        </View>
      ) : (
        <View className="mt-3 overflow-hidden rounded-2xl bg-card dark:bg-card-dark">
          {GUIDANCE.map((t, i) => (
            <Pressable
              key={t.id}
              accessibilityRole="button"
              onPress={() => setTopic(t)}
              style={pressed}
              className={`min-h-14 flex-row items-center px-4 ${i > 0 ? "border-t border-border dark:border-border-dark" : ""}`}
            >
              <Text className="flex-1 text-base text-foreground dark:text-foreground-dark">{t.title}</Text>
              <ChevronRight size={18} color={MUTED(dark)} />
            </Pressable>
          ))}
        </View>
      )}
    </View>
  );
}

/** The guidance as a full sheet over the current screen, with Close. */
export function WhatToDoSheet({ visible, dark, onClose }: { visible: boolean; dark: boolean; onClose: () => void }) {
  const reduce = useReducedMotion(); // Reduce Motion: the sheet fades in instead of sliding
  return (
    <Modal visible={visible} animationType={motionFor(reduce).sheet} presentationStyle="pageSheet" onRequestClose={onClose}>
      <SafeAreaView className="flex-1 bg-background dark:bg-background-dark" edges={["top", "bottom"]}>
        <View className="flex-row items-center px-4 pt-2">
          <Text accessibilityRole="header" className={`flex-1 ${ui.title}`}>
            What to do
          </Text>
          <Pressable accessibilityRole="button" accessibilityLabel="Close" onPress={onClose} hitSlop={8} className="min-h-11 min-w-11 items-center justify-center">
            <X size={20} color={MUTED(dark)} />
          </Pressable>
        </View>
        <ScrollView contentContainerClassName="px-4 pb-10">
          <WhatToDo dark={dark} />
        </ScrollView>
      </SafeAreaView>
    </Modal>
  );
}

/** The button that opens the sheet (homes and Help). */
export function WhatToDoButton({ dark, onPress }: { dark: boolean; onPress: () => void }) {
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityHint="Steps for emergencies, with official sources"
      onPress={onPress}
      style={pressed}
      className="mt-2 min-h-12 flex-row items-center rounded-2xl border border-border px-4 dark:border-border-dark"
    >
      <LifeBuoy size={16} color={MUTED(dark)} />
      <Text className="ml-3 flex-1 text-base font-medium text-foreground dark:text-foreground-dark">What to do</Text>
      <ChevronRight size={18} color={MUTED(dark)} />
    </Pressable>
  );
}
