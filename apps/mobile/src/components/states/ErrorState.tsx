import { Text, View } from "react-native";
import { Button } from "../ui/Button";

/** The first load failed: say so plainly and offer Retry. */
export function ErrorState({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <View accessibilityRole="alert" className="rounded-card border border-border p-4 dark:border-border-dark">
      <Text className="text-body text-foreground dark:text-foreground-dark">{message}</Text>
      <View className="mt-3 self-start">
        <Button title="Retry" variant="secondary" onPress={onRetry} />
      </View>
    </View>
  );
}
