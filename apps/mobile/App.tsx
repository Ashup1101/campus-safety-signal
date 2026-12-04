import "./global.css";
import { forgetSession, updateSessionToken } from "./src/background"; // also defines the task
import { StatusBar } from "expo-status-bar";
import { useEffect, useState } from "react";
import { vars } from "nativewind";
import { Pressable, Text, View } from "react-native";
import { SafeAreaProvider, SafeAreaView } from "react-native-safe-area-context";
import { AUTH_MODE, onNewToken, signOut } from "./src/auth";
import { shownAlerts } from "./src/components/AlertPopup";
import { onAreYouOkAnswer, registerAreYouOk } from "./src/notifications";
import { turnOffPush } from "./src/push";
import { themeVars } from "./src/campus";
import { useCampus, type Session } from "./src/client";
import { SESSION_ENDED_NOTE } from "./src/connection";
import { AppFooter } from "./src/components/AppFooter";
import { Login } from "./src/screens/Login";
import { ParentHome } from "./src/screens/ParentHome";
import { Settings } from "./src/screens/Settings";
import { StudentHome } from "./src/screens/StudentHome";

// One app; the signed-in role decides the screens. Students never see parent screens and parents
// never see student screens. The IUPD console is a separate website and never opens here.
function Screens({
  session,
  onLeave,
  onEnded,
}: {
  session: Session;
  onLeave: () => void;
  onEnded?: () => void;
}) {
  const [settings, setSettings] = useState(false);
  if (session.account.role !== "console" && settings) {
    return <Settings session={session} onBack={() => setSettings(false)} onDeleted={onLeave} />;
  }
  if (session.account.role === "student") {
    return <StudentHome key={session.account.id} session={session} onLeave={onLeave} onEnded={onEnded} onSettings={() => setSettings(true)} />;
  }
  if (session.account.role === "parent") {
    return <ParentHome key={session.account.id} session={session} onLeave={onLeave} onEnded={onEnded} onSettings={() => setSettings(true)} />;
  }
  return (
    <SafeAreaView className="flex-1 justify-center bg-background px-6 dark:bg-background-dark">
      <Text className="text-lg font-semibold text-foreground dark:text-foreground-dark">The IUPD console is on the website.</Text>
      <Pressable accessibilityRole="button" onPress={onLeave} className="mt-4 min-h-11 justify-center">
        <Text className="underline text-foreground dark:text-foreground-dark">Back</Text>
      </Pressable>
    </SafeAreaView>
  );
}

export default function App() {
  const campus = useCampus();
  const [session, setSession] = useState<Session | null>(null);
  const [notice, setNotice] = useState<string | null>(null); // why the sign-in screen is back
  // Pushed "Are you OK?" answers work before sign-in too (the push carries its own answer token).
  useEffect(() => {
    registerAreYouOk();
    return onAreYouOkAnswer(() => {});
  }, []);
  // Supabase renews the sign-in about hourly; a sign-out elsewhere ends the session here too.
  useEffect(
    () =>
      onNewToken((token) => {
        if (token) void updateSessionToken(token);
        setSession((s) => (s && token ? { ...s, token } : null));
      }),
    [],
  );
  const leave = () => {
    // Signing out stops alerts to this phone for this account (the consent itself stays).
    if (session) void turnOffPush(session.token, false);
    void forgetSession();
    shownAlerts.clear(); // the next person to sign in sees a live alert's pop-up too
    setSession(null);
    void signOut();
  };
  // Demo sign-ins end when the server restarts: back to sign-in with a reason, not endless retries.
  const ended = () => {
    leave();
    setNotice(SESSION_ENDED_NOTE);
  };
  const signedIn = (next: Session) => {
    setNotice(null);
    setSession(next);
  };
  return (
    <SafeAreaProvider>
      {/* The campus brand color for every className that uses "primary" (IU's until it answers). */}
      <View style={[{ flex: 1 }, vars(themeVars(campus.theme))]}>
        <StatusBar style="auto" />
        {session ? (
          <Screens session={session} onLeave={leave} onEnded={AUTH_MODE === "demo" ? ended : undefined} />
        ) : (
          <Login onSession={signedIn} notice={notice} />
        )}
        <AppFooter />
      </View>
    </SafeAreaProvider>
  );
}
