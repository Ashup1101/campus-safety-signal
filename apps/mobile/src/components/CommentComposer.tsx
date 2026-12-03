import * as Location from "expo-location";
import { useState } from "react";
import { Text, TextInput, View } from "react-native";
import { apiSend } from "../client";
import { commentOutcome } from "../shared/api";
import { Button } from "./ui/Button";

// A student's comment under a live alert (v24): up to `limit` characters, checked on the server
// (refused with the reason, or held for review). Location is read once to check "nearby" and is
// not saved. Safety first: never stay somewhere unsafe to post.
export function CommentComposer({
  token,
  threadId,
  limit,
  onPosted,
}: {
  token: string;
  threadId: string;
  limit: number;
  onPosted: () => void;
}) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const left = limit - text.length;

  const post = async () => {
    if (!text.trim() || left < 0) return;
    setBusy(true);
    try {
      const { status } = await Location.requestForegroundPermissionsAsync();
      if (status !== "granted") {
        setNote("Location is needed once to check you are nearby. It is not saved.");
        return;
      }
      const here = await Location.getCurrentPositionAsync({ accuracy: Location.Accuracy.Balanced });
      const body = { text, lat: here.coords.latitude, lon: here.coords.longitude };
      const response = await apiSend(`/api/threads/${encodeURIComponent(threadId)}/comments`, token, "POST", body);
      const answer = (await response.json().catch(() => ({}))) as { detail?: string };
      setNote(commentOutcome(response.status, answer.detail));
      if (response.status === 201 || response.status === 202) {
        setText("");
        onPosted();
      }
    } catch {
      setNote("Could not post right now.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <View className="mt-2 gap-2">
      <Text className="text-xs text-muted-foreground dark:text-muted-foreground-dark">Don&apos;t stay to post: move away first.</Text>
      <TextInput
        accessibilityLabel="Your comment"
        value={text}
        onChangeText={setText}
        placeholder="What you see, in a few words"
        maxLength={limit + 20}
        multiline
        className="min-h-11 rounded-field border border-border px-3 py-2 text-sm text-foreground dark:border-border-dark dark:text-foreground-dark"
      />
      <View className="flex-row items-center justify-between">
        <Text
          className={`text-xs ${left < 0 ? "text-foreground dark:text-foreground-dark" : "text-muted-foreground dark:text-muted-foreground-dark"}`}
          accessibilityLabel={left < 0 ? `${-left} characters too many` : `${left} characters left`}
        >
          {left < 0 ? `${-left} too many` : `${text.length}/${limit}`}
        </Text>
        <Button title="Post" size="sm" onPress={post} loading={busy} disabled={!text.trim() || left < 0} />
      </View>
      {note && (
        <Text accessibilityLiveRegion="polite" className="text-xs text-foreground dark:text-foreground-dark">
          {note}
        </Text>
      )}
    </View>
  );
}
