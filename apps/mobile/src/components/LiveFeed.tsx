import * as Location from "expo-location";
import { ArrowUp, Flag, Users } from "lucide-react-native";
import { useEffect, useRef, useState } from "react";
import { AccessibilityInfo, Pressable, Text, TextInput, View } from "react-native";
import { api, apiSend } from "../client";
import { consentsApi } from "../consents";
import {
  allowedTags,
  commentOutcome,
  minutesAgo,
  type LiveComment,
  type NotesSettings,
  type ThreadComments,
  type ThreadNotes,
} from "../shared/api";
import { NoteComposer } from "./NoteComposer";
import { pressed } from "./ui";

// "Live from students nearby" (v24 redesign): one feed under the alert. Confirmed notes are chips
// ("Police on scene · 3"), comments are chat bubbles (yours on the right), and students nearby
// can tap a safety tag or type a short comment. Everything is unverified and never says who.
// Parents read along. The feed refetches when the server says this thread changed.
export function LiveFeed({
  token,
  threadId,
  notesVersion,
  commentsVersion,
  muted,
  accent,
  student,
}: {
  token: string;
  threadId: string;
  notesVersion: number;
  commentsVersion: number;
  muted: string;
  accent: string;
  student?: { live: boolean; closed: boolean }; // students may post; parents read only
}) {
  const [notes, setNotes] = useState<ThreadNotes | null>(null);
  const [comments, setComments] = useState<ThreadComments | null>(null);
  const [settings, setSettings] = useState<NotesSettings | null>(null);
  const [refresh, setRefresh] = useState(0);
  const [reported, setReported] = useState<number[]>([]);
  const [note, setNote] = useState<string | null>(null);
  const seen = useRef<number | null>(null);
  const path = `/api/threads/${encodeURIComponent(threadId)}`;

  useEffect(() => {
    let current = true;
    api<ThreadNotes>(`${path}/notes`, token).then((n) => current && setNotes(n), () => current && setNotes(null));
    return () => {
      current = false;
    };
  }, [token, path, notesVersion, refresh]);
  useEffect(() => {
    let current = true;
    api<ThreadComments>(`${path}/comments`, token).then((c) => current && setComments(c), () => current && setComments(null));
    return () => {
      current = false;
    };
  }, [token, path, commentsVersion, refresh]);
  useEffect(() => {
    if (student) api<NotesSettings>("/api/notes/config", token).then(setSettings, () => {});
  }, [token, student]);

  const bubbles = (comments?.comments ?? []).filter((c) => !reported.includes(c.id) && (c.state === "visible" || c.mine));
  const newest = bubbles.find((c) => !c.mine)?.id ?? null;
  useEffect(() => {
    if (newest !== null && seen.current !== null && newest > seen.current) {
      AccessibilityInfo.announceForAccessibilityWithOptions("New comment from a student nearby", { queue: true });
    }
    if (newest !== null) seen.current = newest;
  }, [newest]);

  const notesOn = notes?.enabled ?? false;
  const commentsOn = comments?.enabled ?? false;
  if (!notesOn && !commentsOn) return null;

  const here = async (): Promise<{ lat: number; lon: number } | null> => {
    const { status } = await Location.requestForegroundPermissionsAsync();
    if (status !== "granted") {
      setNote("Location is needed once to check you are nearby. It is not saved.");
      return null;
    }
    const at = await Location.getCurrentPositionAsync({ accuracy: Location.Accuracy.Balanced });
    return { lat: at.coords.latitude, lon: at.coords.longitude };
  };

  const tapTag = async (tag: string, retried = false) => {
    try {
      const at = await here();
      if (!at) return;
      const response = await apiSend(`${path}/note`, token, notes?.mine ? "PUT" : "POST", { tag, text: null, ...at });
      const answer = (await response.json().catch(() => ({}))) as { detail?: string; state?: string };
      if (response.status === 403 && answer.detail?.includes("community notes") && !retried) {
        await consentsApi.choose(token, "notes", true).catch(() => null); // tapping a tag is the yes
        return tapTag(tag, true);
      }
      setNote(response.ok ? `Added "${tag}". It shows once others nearby say the same.` : `Not added: ${answer.detail ?? "try again"}.`);
      if (response.ok) setRefresh((n) => n + 1);
    } catch {
      setNote("Could not add it right now.");
    }
  };

  const report = (id: number) => {
    setReported((r) => [...r, id]);
    apiSend(`/api/comments/${id}/report`, token, "POST").catch(() => {});
  };

  const live = Boolean(student?.live);
  const tags = student && settings ? allowedTags(settings, student.live, student.closed) : [];
  return (
    <View className="gap-3 py-3">
      {notesOn && (notes?.notes.length ?? 0) > 0 && (
        <View className="flex-row flex-wrap gap-2">
          {notes?.notes.map((group) => (
            <View key={group.tag} className="flex-row items-center gap-1.5 rounded-full border px-3 py-1.5" style={{ borderColor: accent }}>
              <Users size={14} color={accent} />
              <Text className="text-sm font-medium text-foreground dark:text-foreground-dark">
                {group.tag} · {group.people}
              </Text>
            </View>
          ))}
        </View>
      )}
      {commentsOn && bubbles.length === 0 && (notes?.notes.length ?? 0) === 0 && (
        <Text className="text-sm text-muted-foreground dark:text-muted-foreground-dark">
          {comments?.open ? "Nothing from students nearby yet." : "Comments are closed for this alert."}
        </Text>
      )}
      {bubbles.map((c) => (
        <Bubble key={c.id} comment={c} muted={muted} accent={accent} onReport={() => report(c.id)} />
      ))}
      {notes?.mine && notes.mine.state !== "visible" && (
        <Text className="text-xs text-muted-foreground dark:text-muted-foreground-dark">
          Your tag &quot;{notes.mine.tag}&quot; shows once others nearby say the same.
        </Text>
      )}
      {student && live && tags.length > 0 && (
        <View className="flex-row flex-wrap gap-2">
          {tags.map((tag) => (
            <Pressable
              key={tag}
              accessibilityRole="button"
              accessibilityLabel={`Add the tag ${tag}`}
              onPress={() => tapTag(tag)}
              style={pressed}
              className="min-h-11 justify-center rounded-full bg-muted px-4 dark:bg-muted-dark"
            >
              <Text className="text-sm font-medium text-foreground dark:text-foreground-dark">+ {tag}</Text>
            </Pressable>
          ))}
        </View>
      )}
      {student && !live && notes && settings && (
        <NoteComposer
          key={notes.mine?.tag ?? "new"}
          token={token}
          threadId={threadId}
          live={student.live}
          closed={student.closed}
          mine={notes.mine}
          onSaved={() => setRefresh((n) => n + 1)}
        />
      )}
      {student && live && comments?.can_post && comments.open && commentsOn && (
        <ChatBar token={token} path={path} limit={comments.text_limit} accent={accent} muted={muted} onPosted={() => setRefresh((n) => n + 1)} onNote={setNote} />
      )}
      {!student && (
        <Text className="text-xs text-muted-foreground dark:text-muted-foreground-dark">Students near the area post here. You can read along.</Text>
      )}
      {note && (
        <Text accessibilityLiveRegion="polite" className="text-xs text-foreground dark:text-foreground-dark">
          {note}
        </Text>
      )}
    </View>
  );
}

function Bubble({ comment, muted, accent, onReport }: { comment: LiveComment; muted: string; accent: string; onReport: () => void }) {
  const mine = comment.mine;
  const held = comment.state === "held";
  return (
    <View className={`max-w-[88%] gap-1 ${mine ? "self-end items-end" : "self-start"}`}>
      <View
        className={`rounded-3xl px-4 py-2.5 ${mine ? "rounded-br-md" : "rounded-bl-md bg-muted dark:bg-muted-dark"}`}
        style={mine ? { backgroundColor: `${accent}22`, borderWidth: held ? 1 : 0, borderStyle: "dashed", borderColor: accent } : undefined}
      >
        <Text className="text-base text-foreground dark:text-foreground-dark">{comment.text}</Text>
      </View>
      <View className="flex-row items-center gap-1">
        <Text className="text-xs text-muted-foreground dark:text-muted-foreground-dark">
          {mine ? (held ? "You · held for review" : "You") : comment.by} · {minutesAgo(comment.minutes_ago)}
        </Text>
        {!mine && (
          <Pressable accessibilityRole="button" accessibilityLabel={`Report the comment "${comment.text}"`} onPress={onReport} hitSlop={10} className="min-h-11 min-w-11 items-center justify-center">
            <Flag size={13} color={muted} />
          </Pressable>
        )}
      </View>
    </View>
  );
}

function ChatBar({
  token,
  path,
  limit,
  accent,
  muted,
  onPosted,
  onNote,
}: {
  token: string;
  path: string;
  limit: number;
  accent: string;
  muted: string;
  onPosted: () => void;
  onNote: (words: string) => void;
}) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const left = limit - text.length;
  const ready = text.trim().length > 0 && left >= 0 && !busy;

  const send = async () => {
    if (!ready) return;
    setBusy(true);
    try {
      const { status } = await Location.requestForegroundPermissionsAsync();
      if (status !== "granted") {
        onNote("Location is needed once to check you are nearby. It is not saved.");
        return;
      }
      const at = await Location.getCurrentPositionAsync({ accuracy: Location.Accuracy.Balanced });
      const response = await apiSend(`${path}/comments`, token, "POST", { text, lat: at.coords.latitude, lon: at.coords.longitude });
      const answer = (await response.json().catch(() => ({}))) as { detail?: string };
      onNote(commentOutcome(response.status, answer.detail));
      if (response.status === 201 || response.status === 202) {
        setText("");
        onPosted();
      }
    } catch {
      onNote("Could not post right now.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <View className="gap-1">
      <View className="flex-row items-end gap-2 rounded-3xl border border-border bg-card px-3 py-1.5 dark:border-border-dark dark:bg-card-dark">
        <TextInput
          accessibilityLabel="Your comment"
          value={text}
          onChangeText={setText}
          placeholder="Share a calm, helpful update (like a closed road)"
          placeholderTextColor={muted}
          multiline
          maxLength={limit + 20}
          className="max-h-28 min-h-11 flex-1 py-2.5 text-base text-foreground dark:text-foreground-dark"
        />
        <Pressable
          accessibilityRole="button"
          accessibilityLabel="Post comment"
          accessibilityState={{ disabled: !ready, busy }}
          onPress={send}
          disabled={!ready}
          style={pressed}
          className="mb-1 h-11 w-11 items-center justify-center rounded-full"
        >
          <View className="h-9 w-9 items-center justify-center rounded-full" style={{ backgroundColor: ready ? accent : `${accent}55` }}>
            <ArrowUp size={18} color="#ffffff" />
          </View>
        </Pressable>
      </View>
      <Text className="px-2 text-xs text-muted-foreground dark:text-muted-foreground-dark">
        {left < 0 ? `${-left} characters too many` : `${text.length}/${limit}`} · Don&apos;t stay to post: move away first.
      </Text>
    </View>
  );
}
