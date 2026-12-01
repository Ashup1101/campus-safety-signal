import { useState } from "react";
import { Text, TextInput, View } from "react-native";
import { apiSend } from "../client";
import { Button } from "./ui/Button";

const MAX = 1000;

/** Settings → "Send feedback": a short note to the pilot team. Only the text and your role are
 * kept (no location, no device data); the console never shows who sent it. */
export function Feedback({ token }: { token: string }) {
  const [text, setText] = useState("");
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const send = async () => {
    if (!text.trim()) return setNote("Write something first.");
    setBusy(true);
    const response = await apiSend("/api/feedback", token, "POST", { text }).catch(() => null);
    setBusy(false);
    if (response?.ok) {
      setText("");
      setNote("Thanks! The pilot team reads every note.");
    } else {
      setNote(
        response?.status === 429
          ? "Thanks! That's 5 today; send more tomorrow."
          : "Could not send that. Check your connection and try again.",
      );
    }
  };
  return (
    <View>
      <Text className="mb-2 text-caption text-muted-foreground dark:text-muted-foreground-dark">
        Tell us what works and what doesn&apos;t. Only your words and whether you are a student or parent are
        kept. For an emergency, call 911.
      </Text>
      <TextInput
        accessibilityLabel="Your feedback"
        multiline
        maxLength={MAX}
        value={text}
        onChangeText={setText}
        placeholder="What should we change?"
        className="min-h-24 rounded-xl border border-border px-4 py-3 text-foreground dark:border-border-dark dark:text-foreground-dark"
        style={{ textAlignVertical: "top" }}
      />
      <Text className="mt-1 self-end text-caption text-muted-foreground dark:text-muted-foreground-dark">
        {text.length}/{MAX}
      </Text>
      <View className="mt-2">
        <Button title="Send feedback" variant="secondary" full loading={busy} onPress={send} />
      </View>
      {note && <Text className="mt-2 text-caption text-muted-foreground dark:text-muted-foreground-dark">{note}</Text>}
    </View>
  );
}
