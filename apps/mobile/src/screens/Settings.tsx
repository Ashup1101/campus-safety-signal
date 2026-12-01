import { ArrowLeft } from "lucide-react-native";
import { useCallback, useEffect, useState } from "react";
import { Pressable, ScrollView, Text, TextInput, View, useColorScheme } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { api, apiSend, type Session } from "../client";
import { Ask, Resources } from "../components/AskAndResources";
import { Feedback } from "../components/Feedback";
import { HomeAndCheckIns } from "../components/HomeAndCheckIns";
import { LocationPermission } from "../components/LocationPermission";
import { NotificationChoices } from "../components/NotificationChoices";
import { PhoneAlerts } from "../components/PhoneAlerts";
import { YourChoices } from "../components/YourChoices";
import { ZonesEditor } from "../components/ZonesEditor";
import { WhatToDoButton, WhatToDoSheet } from "../components/WhatToDo";
import tokens from "../shared/tokens.json";
import { Card } from "../components/ui/Card";
import { Button } from "../components/ui/Button";
import { ui } from "../components/ui";

interface Invite {
  id: number;
  from: string;
  student_email: string;
  status: "pending" | "accepted" | "declined";
  relationship: string;
}
interface Link {
  id: string;
  name: string;
}
const RELATIONSHIPS = [
  { value: "mother", label: "Mother" },
  { value: "father", label: "Father" },
  { value: "guardian", label: "Guardian" },
];

// iOS-style grouped list: the section name sits above its card; the delete section is outlined.
function Section({ title, children, danger }: { title: string; children: React.ReactNode; danger?: boolean }) {
  return (
    <View>
      <Text accessibilityRole="header" className={`px-1 ${ui.section}`}>
        {title}
      </Text>
      <Card variant={danger ? "calm" : "default"} className={danger ? "border-primary dark:border-primary-dark" : ""}>
        {children}
      </Card>
    </View>
  );
}

function Choice({ label, onPress, selected }: { label: string; onPress: () => void; selected?: boolean }) {
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityState={{ selected: !!selected }}
      onPress={onPress}
      className={`min-h-11 flex-1 items-center justify-center rounded-pill border px-4 ${selected ? "border-primary" : "border-border dark:border-border-dark"}`}
    >
      <Text className="text-label text-foreground dark:text-foreground-dark">{label}</Text>
    </Pressable>
  );
}

// Settings for the signed-in person: linking (parents invite, students decide), and more below.
export function Settings({
  session,
  onBack,
  onDeleted,
}: {
  session: Session;
  onBack: () => void;
  onDeleted: () => void;
}) {
  const dark = useColorScheme() === "dark";
  const muted = dark ? "#c9bba9" : "#5c4f4a";
  const token = session.token;
  const parent = session.account.role === "parent";
  const [links, setLinks] = useState<Link[]>([]);
  const [invites, setInvites] = useState<Invite[]>([]);
  const [email, setEmail] = useState("");
  const [relationship, setRelationship] = useState("mother");
  const [own, setOwn] = useState("");
  const [note, setNote] = useState<string | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [guide, setGuide] = useState(false);
  const deleteMe = async () => {
    const response = await apiSend("/api/me", token, "DELETE");
    if (response.status === 204) onDeleted();
    else setNote(response.status === 403 ? "The demo's test accounts stay. Delete works for your own account." : "Could not delete right now.");
  };

  const refresh = useCallback(() => {
    api<Link[]>("/api/links", token).then(setLinks, () => {});
    api<Invite[]>("/api/invites", token).then(setInvites, () => {});
  }, [token]);
  useEffect(refresh, [refresh]);

  const invite = async () => {
    const chosen = relationship === "own" ? own : relationship;
    const response = await apiSend("/api/invites", token, "POST", { student_email: email, relationship: chosen });
    setNote(
      response.ok
        ? "Invite sent. Your student decides whether to accept."
        : response.status === 409
          ? "An invite to this student is already waiting."
          : "Check the email, and use mother, father, guardian or a few plain words.",
    );
    refresh();
  };
  const answer = async (id: number, choice: "accept" | "decline") => {
    await apiSend(`/api/invites/${id}/${choice}`, token, "POST");
    refresh();
  };
  const unlink = async (id: string) => {
    await apiSend(`/api/links/${id}`, token, "DELETE");
    refresh();
  };

  return (
    <SafeAreaView className="flex-1 bg-background dark:bg-background-dark" edges={["top"]}>
      <View className="flex-row items-center px-2 py-2">
        <Pressable accessibilityRole="button" accessibilityLabel="Back" onPress={onBack} className="min-h-11 min-w-11 items-center justify-center">
          <ArrowLeft size={20} color={muted} />
        </Pressable>
        <Text accessibilityRole="header" className={ui.title}>Settings</Text>
      </View>
      <ScrollView contentContainerClassName="px-4 pb-10">
        {parent ? (
          <Section title="Link with your student">
            <TextInput
              accessibilityLabel="Your student's email"
              placeholder="Your student's email"
              value={email}
              onChangeText={setEmail}
              autoCapitalize="none"
              className="mb-3 rounded-field border border-border px-4 py-3 text-foreground dark:border-border-dark dark:text-foreground-dark"
            />
            <Text className="mb-2 text-caption text-muted-foreground dark:text-muted-foreground-dark">I am their</Text>
            <View className="mb-2 flex-row gap-2">
              {RELATIONSHIPS.map((r) => (
                <Choice key={r.value} label={r.label} selected={relationship === r.value} onPress={() => setRelationship(r.value)} />
              ))}
            </View>
            <Choice label="In my own words" selected={relationship === "own"} onPress={() => setRelationship("own")} />
            {relationship === "own" && (
              <TextInput
                accessibilityLabel="Relationship in your own words"
                placeholder="e.g. Aunt Maria"
                value={own}
                onChangeText={setOwn}
                className="mt-2 rounded-field border border-border px-4 py-3 text-foreground dark:border-border-dark dark:text-foreground-dark"
              />
            )}
            <Text className="mt-2 text-caption text-muted-foreground dark:text-muted-foreground-dark">
              Your student sees this name whenever you look at their location.
            </Text>
            <View className="mt-3">
              <Button title="Send invite" variant="secondary" full onPress={invite} />
            </View>
            {invites.map((i) => (
              <Text key={i.id} className="mt-2 text-caption text-muted-foreground dark:text-muted-foreground-dark">
                {i.student_email}: {i.status}
              </Text>
            ))}
          </Section>
        ) : (
          invites
            .filter((i) => i.status === "pending")
            .map((i) => (
              <Section key={i.id} title={`${i.from} wants to link with you`}>
                <Text className="mb-3 text-body text-foreground dark:text-foreground-dark">
                  You will see them as "{i.relationship}". They can see your location only when you choose to share,
                  and only while their screen is open. You can unlink anytime.
                </Text>
                <View className="flex-row gap-2">
                  <View className="flex-1">
                    <Button title="Accept" variant="primary" full onPress={() => answer(i.id, "accept")} />
                  </View>
                  <View className="flex-1">
                    <Button title="Decline" variant="secondary" full onPress={() => answer(i.id, "decline")} />
                  </View>
                </View>
              </Section>
            ))
        )}
        <Section title={parent ? "Linked students" : "Linked family"}>
          {links.length === 0 ? (
            <Text className="text-body text-muted-foreground dark:text-muted-foreground-dark">Nobody linked.</Text>
          ) : (
            links.map((l, i) => (
              <View
                key={l.id}
                className={`min-h-14 flex-row items-center justify-between ${i > 0 ? "border-t border-border dark:border-border-dark" : ""}`}
              >
                <Text className="text-body text-foreground dark:text-foreground-dark">{l.name}</Text>
                <Button title="Unlink" variant="quiet" size="sm" accessibilityLabel={`Unlink ${l.name}`} onPress={() => unlink(l.id)} />
              </View>
            ))
          )}
        </Section>
        {!parent && (
          <Section title="Location">
            <LocationPermission />
          </Section>
        )}
        {!parent && (
          <Section title="Home and check-ins">
            <HomeAndCheckIns />
          </Section>
        )}
        <Section title="Alerts on this phone">
          <PhoneAlerts token={token} />
        </Section>
        <Section title="Notifications">
          <NotificationChoices token={token} />
        </Section>
        <Section title="Your choices">
          <YourChoices token={token} role={parent ? "parent" : "student"} />
        </Section>
        <Section title="Ask about past incidents">
          <Ask token={token} />
        </Section>
        <Section title="Help">
          <Resources />
          <WhatToDoButton dark={dark} onPress={() => setGuide(true)} />
          <WhatToDoSheet visible={guide} dark={dark} onClose={() => setGuide(false)} />
        </Section>
        <Section title="Send feedback">
          <Feedback token={token} />
        </Section>
        <Section title="Watch zones">
          <ZonesEditor token={token} zoneColor={tokens.zone[dark ? "dark" : "light"]} />
        </Section>
        <Section title="Delete my account" danger>
          {confirming ? (
            <>
              <Text className="mb-3 text-body text-foreground dark:text-foreground-dark">
                This removes your account, your links, invites, watch zones, inbox and sign-in links right away. It
                cannot be undone.
              </Text>
              <View className="flex-row gap-2">
                <View className="flex-1">
                  <Button title="Delete everything" variant="danger" full onPress={deleteMe} />
                </View>
                <View className="flex-1">
                  <Button title="Keep my account" variant="secondary" full onPress={() => setConfirming(false)} />
                </View>
              </View>
            </>
          ) : (
            <Button title="Delete my account" variant="danger" full onPress={() => setConfirming(true)} />
          )}
        </Section>
        {note && <Text className="mt-3 text-caption text-muted-foreground dark:text-muted-foreground-dark">{note}</Text>}
      </ScrollView>
    </SafeAreaView>
  );
}
