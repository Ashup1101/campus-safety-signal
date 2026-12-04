import { Shield, UserRound } from "lucide-react-native";
import * as Linking from "expo-linking";
import { useEffect, useState } from "react";
import {
  Keyboard,
  KeyboardAvoidingView,
  Platform,
  Pressable,
  ScrollView,
  Text,
  TextInput,
  TouchableWithoutFeedback,
  View,
  useColorScheme,
} from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import {
  AUTH_MODE,
  chooseRole,
  emailLink,
  serverState,
  tokenFromLink,
} from "../auth";
import { brandColor } from "../campus";
import { Button } from "../components/ui/Button";
import {
  login,
  requestLink,
  signInWithLink,
  signUp,
  useCampus,
  type Session,
} from "../client";

// Test accounts on the local demo server, behind the "Demo accounts" button only.
const DEMO = [
  { id: "student_sam", name: "Sam", note: "Student" },
  { id: "student_alex", name: "Alex", note: "Student" },
  { id: "parent_mom", name: "Sam's mom", note: "Parent" },
  { id: "parent_dad", name: "Alex's dad", note: "Parent" },
];
type Mode = "signin" | "signup" | "demo";

function Field(props: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  last?: boolean; // the last field says "Done"; the others move on
  onSubmit?: () => void;
}) {
  return (
    <View className="mb-3">
      <Text className="mb-1 text-caption text-muted-foreground dark:text-muted-foreground-dark">
        {props.label}
      </Text>
      <TextInput
        accessibilityLabel={props.label}
        value={props.value}
        onChangeText={props.onChange}
        autoCapitalize="none"
        autoCorrect={false}
        returnKeyType={props.last ? "done" : "next"}
        blurOnSubmit={props.last ?? false}
        onSubmitEditing={
          props.last ? (props.onSubmit ?? Keyboard.dismiss) : undefined
        }
        className="rounded-field border border-border bg-card px-4 py-3 text-body text-foreground dark:border-border-dark dark:bg-card-dark dark:text-foreground-dark"
      />
    </View>
  );
}

function Action({
  label,
  onPress,
  primary,
}: {
  label: string;
  onPress: () => void;
  primary?: boolean;
}) {
  return (
    <View className="mb-3">
      <Button
        title={label}
        variant={primary ? "primary" : "secondary"}
        full
        onPress={onPress}
      />
    </View>
  );
}

/** AUTH_MODE=supabase: email -> Supabase link in the real inbox -> the link opens the app signed
 * in; the first time, the person says once whether they are a student or a parent. */
function EmailSignIn({ onSession }: { onSession: (session: Session) => void }) {
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [token, setToken] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);

  useEffect(() => {
    const open = async (url: string | null) => {
      if (!url || !url.includes("auth-callback")) return;
      const access = await tokenFromLink(url);
      if (!access)
        return setNote("This sign-in link has expired. Ask for a new one.");
      try {
        const state = await serverState(access);
        if (state.state === "active")
          onSession({ token: access, account: state.account });
        else setToken(access);
      } catch (e) {
        setNote((e as Error).message);
      }
    };
    Linking.getInitialURL().then(open);
    const listener = Linking.addEventListener("url", ({ url }) => open(url));
    return () => listener.remove();
  }, [onSession]);

  if (token) {
    return (
      <>
        <Text className="mb-3 text-lg font-semibold text-foreground dark:text-foreground-dark">
          One last step
        </Text>
        <Field label="Your name" value={name} onChange={setName} last />
        <View className="flex-row gap-2">
          {(["student", "parent"] as const).map((role) => (
            <View key={role} className="flex-1">
              <Action
                label={
                  role === "student"
                    ? "I'm a student"
                    : "I'm a parent or guardian"
                }
                onPress={() =>
                  chooseRole(token, role, name).then(onSession, (e: Error) =>
                    setNote(e.message),
                  )
                }
              />
            </View>
          ))}
        </View>
        {note && (
          <Text className="mb-3 text-sm text-muted-foreground dark:text-muted-foreground-dark">
            {note}
          </Text>
        )}
      </>
    );
  }
  return (
    <>
      <Field label="Email" value={email} onChange={setEmail} last />
      <Action
        primary
        label="Email me a sign-in link"
        onPress={() =>
          emailLink(email).then(
            (e) =>
              setNote(e ?? "Check your inbox and open the link on this phone."),
            () =>
              setNote(
                "We could not reach the sign-in service. Try again in a minute.",
              ),
          )
        }
      />
      {note && (
        <Text className="mb-3 text-sm text-muted-foreground dark:text-muted-foreground-dark">
          {note}
        </Text>
      )}
    </>
  );
}

export function Login({
  onSession,
  notice = null,
}: {
  onSession: (session: Session) => void;
  notice?: string | null; // why this screen is back (a sign-in that ended)
}) {
  const dark = useColorScheme() === "dark";
  const campus = useCampus();
  const primary = brandColor(campus.theme, dark);
  const [mode, setMode] = useState<Mode>("signin");
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [role, setRole] = useState<"student" | "parent">("student");
  const [link, setLink] = useState("");
  const [note, setNote] = useState<string | null>(notice);
  const offline = () =>
    setNote("The demo server is not running. Start it with `make demo`.");
  const sent = "We sent a sign-in link to your mailbox. Paste it below.";

  return (
    <SafeAreaView className="flex-1 bg-background dark:bg-background-dark">
      <KeyboardAvoidingView
        className="flex-1"
        behavior={Platform.OS === "ios" ? "padding" : undefined}
      >
        <ScrollView
          keyboardShouldPersistTaps="handled"
          keyboardDismissMode="on-drag"
          contentContainerClassName="flex-grow justify-center px-6 py-6"
        >
          <TouchableWithoutFeedback
            accessible={false}
            onPress={Keyboard.dismiss}
          >
            <View>
              <Shield size={32} color={primary} />
              <Text className="mt-3 text-2xl font-semibold text-foreground dark:text-foreground-dark">
                Campus Safety Signal
              </Text>
              <Text className="mb-6 mt-1 text-muted-foreground dark:text-muted-foreground-dark">
                For {campus.short_name} students and their families. Not an
                official {campus.institution} service.
              </Text>
              {AUTH_MODE === "supabase" && (
                <EmailSignIn onSession={onSession} />
              )}
              {AUTH_MODE === "demo" && mode === "signup" && (
                <>
                  <Field label="Your name" value={name} onChange={setName} />
                  <Field label="Email" value={email} onChange={setEmail} last />
                  <View
                    className="mb-3 flex-row gap-2"
                    accessibilityRole="radiogroup"
                  >
                    {(["student", "parent"] as const).map((r) => (
                      <Pressable
                        key={r}
                        accessibilityRole="radio"
                        accessibilityState={{ checked: role === r }}
                        onPress={() => setRole(r)}
                        className={`min-h-11 flex-1 items-center justify-center rounded-full border px-4 ${role === r ? "border-primary" : "border-border dark:border-border-dark"}`}
                      >
                        <Text className="text-foreground dark:text-foreground-dark">
                          {r === "student"
                            ? "I'm a student"
                            : "I'm a parent or guardian"}
                        </Text>
                      </Pressable>
                    ))}
                  </View>
                  <Action
                    primary
                    label="Create my account"
                    onPress={() =>
                      signUp(email, role, name).then(
                        (e) => setNote(e ?? sent),
                        offline,
                      )
                    }
                  />
                </>
              )}
              {AUTH_MODE === "demo" && mode === "signin" && (
                <>
                  <Field label="Email" value={email} onChange={setEmail} last />
                  <Action
                    label="Send me a sign-in link"
                    onPress={() =>
                      requestLink(email).then(
                        (e) => setNote(e ?? sent),
                        offline,
                      )
                    }
                  />
                </>
              )}
              {AUTH_MODE === "demo" && mode !== "demo" && (
                <>
                  <Field
                    label="Sign-in link"
                    value={link}
                    onChange={setLink}
                    last
                    onSubmit={() =>
                      signInWithLink(link).then(onSession, (e: Error) =>
                        setNote(e.message),
                      )
                    }
                  />
                  <Action
                    primary
                    label="Sign in"
                    onPress={() =>
                      signInWithLink(link).then(onSession, (e: Error) =>
                        setNote(e.message),
                      )
                    }
                  />
                </>
              )}
              {AUTH_MODE === "demo" &&
                mode === "demo" &&
                DEMO.map((account) => (
                  <Pressable
                    key={account.id}
                    accessibilityRole="button"
                    onPress={() => login(account.id).then(onSession, offline)}
                    className="mb-3 min-h-11 flex-row items-center rounded-xl border border-border bg-card p-4 dark:border-border-dark dark:bg-card-dark"
                  >
                    <UserRound size={20} color={primary} />
                    <View className="ml-3">
                      <Text className="font-semibold text-foreground dark:text-foreground-dark">
                        {account.name}
                      </Text>
                      <Text className="text-xs text-muted-foreground dark:text-muted-foreground-dark">
                        {account.note} (test account)
                      </Text>
                    </View>
                  </Pressable>
                ))}
              {AUTH_MODE === "demo" && note && (
                <Text className="mb-3 text-sm text-muted-foreground dark:text-muted-foreground-dark">
                  {note}
                </Text>
              )}
              <View
                className={`mt-2 flex-row flex-wrap gap-4 ${AUTH_MODE === "demo" ? "" : "hidden"}`}
              >
                {mode !== "signin" && (
                  <Text
                    onPress={() => setMode("signin")}
                    className="text-sm underline text-foreground dark:text-foreground-dark"
                  >
                    I have an account
                  </Text>
                )}
                {mode !== "signup" && (
                  <Text
                    onPress={() => setMode("signup")}
                    className="text-sm underline text-foreground dark:text-foreground-dark"
                  >
                    New here? Sign up
                  </Text>
                )}
                {mode !== "demo" && (
                  <Text
                    onPress={() => setMode("demo")}
                    className="text-sm underline text-foreground dark:text-foreground-dark"
                  >
                    Demo accounts
                  </Text>
                )}
              </View>
            </View>
          </TouchableWithoutFeedback>
        </ScrollView>
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}
