import type { ReactNode } from "react";
import { Text, View } from "react-native";

/** Nothing here yet: one plain sentence and, when there is one, a single next step. */
export function EmptyState({ message, next }: { message: string; next?: ReactNode }) {
  return (
    <View className="rounded-card border border-border p-4 dark:border-border-dark">
      <Text className="text-body text-muted-foreground dark:text-muted-foreground-dark">{message}</Text>
      {next ? <View className="mt-3">{next}</View> : null}
    </View>
  );
}
