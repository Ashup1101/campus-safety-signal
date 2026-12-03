import { Flag, MessageSquare } from "lucide-react-native";
import { useEffect, useRef, useState } from "react";
import { AccessibilityInfo, Pressable, Text, View } from "react-native";
import { api, apiSend } from "../client";
import { minutesAgo, type ThreadComments } from "../shared/api";
import { CommentComposer } from "./CommentComposer";

// Live comments under an official alert (v24): newest first, labelled unverified, never who posted.
// Students nearby may post while the alert is live; parents read. The list refetches when the
// server says this thread's comments changed (version); a new comment is announced politely.
export function LiveComments({
  token,
  threadId,
  version,
  muted,
  live,
}: {
  token: string;
  threadId: string;
  version: number;
  muted: string;
  live: boolean;
}) {
  const [found, setFound] = useState<ThreadComments | null>(null);
  const [refresh, setRefresh] = useState(0);
  const [reported, setReported] = useState<number[]>([]);
  const seen = useRef<number | null>(null);

  useEffect(() => {
    let current = true;
    api<ThreadComments>(`/api/threads/${encodeURIComponent(threadId)}/comments`, token).then(
      (comments) => current && setFound(comments),
      () => current && setFound(null),
    );
    return () => {
      current = false;
    };
  }, [token, threadId, version, refresh]);

  const visible = (found?.comments ?? []).filter((c) => c.state === "visible" && !reported.includes(c.id));
  const newest = visible[0]?.id ?? null;
  useEffect(() => {
    // Announce new comments without interrupting VoiceOver (queued after what it is reading).
    if (newest !== null && seen.current !== null && newest > seen.current) {
      AccessibilityInfo.announceForAccessibilityWithOptions("New comment from a student nearby", { queue: true });
    }
    if (newest !== null) seen.current = newest;
  }, [newest]);

  if (!found || !found.enabled) return null;
  const report = (id: number) => {
    setReported((r) => [...r, id]);
    apiSend(`/api/comments/${id}/report`, token, "POST").catch(() => {});
  };
  const mineHeld = found.comments.filter((c) => c.mine && c.state === "held");
  return (
    <View className="mt-3 border-t border-border pt-2 dark:border-border-dark">
      <View className="flex-row items-center gap-2">
        <MessageSquare size={16} color={muted} />
        <Text accessibilityRole="header" className="text-sm font-medium text-foreground dark:text-foreground-dark">
          {found.label}
        </Text>
      </View>
      {!found.open && (
        <Text className="mt-1 text-xs text-muted-foreground dark:text-muted-foreground-dark">Comments are closed for this alert.</Text>
      )}
      {visible.length === 0 && found.open && (
        <Text className="mt-1 text-xs text-muted-foreground dark:text-muted-foreground-dark">No comments yet.</Text>
      )}
      <View className="mt-1 gap-2">
        {visible.map((c) => (
          <View key={c.id} className="flex-row items-start gap-2">
            <View className="flex-1">
              <Text className="text-sm text-foreground dark:text-foreground-dark">&quot;{c.text}&quot;</Text>
              <Text className="text-xs text-muted-foreground dark:text-muted-foreground-dark">
                {c.by} · {minutesAgo(c.minutes_ago)}
              </Text>
            </View>
            {!c.mine && (
              <Pressable
                accessibilityRole="button"
                accessibilityLabel={`Report the comment "${c.text}"`}
                onPress={() => report(c.id)}
                hitSlop={8}
                className="min-h-11 min-w-11 items-center justify-center"
              >
                <Flag size={14} color={muted} />
              </Pressable>
            )}
          </View>
        ))}
        {mineHeld.map((c) => (
          <Text key={c.id} className="text-xs text-muted-foreground dark:text-muted-foreground-dark">
            Your comment &quot;{c.text}&quot; is held for review.
          </Text>
        ))}
      </View>
      {found.can_post && found.open && live && (
        <CommentComposer token={token} threadId={threadId} limit={found.text_limit} onPosted={() => setRefresh((n) => n + 1)} />
      )}
    </View>
  );
}
