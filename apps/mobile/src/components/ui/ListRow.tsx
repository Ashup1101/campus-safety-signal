import type { ReactNode } from "react";
import { Text, View } from "react-native";

/** One settings row: label (text-body), detail (text-caption, muted), the control on the right.
 * At least 44 pt tall; a hairline above every row except the first. */
export function ListRow({
  label,
  detail,
  first = false,
  children,
}: {
  label: string;
  detail?: string;
  first?: boolean;
  children?: ReactNode;
}) {
  return (
    <View
      className={`min-h-14 flex-row items-center gap-3 py-2 ${first ? "" : "border-t border-border dark:border-border-dark"}`}
    >
      <View className="flex-1">
        <Text className="text-body text-foreground dark:text-foreground-dark">{label}</Text>
        {detail ? (
          <Text className="mt-0.5 text-caption text-muted-foreground dark:text-muted-foreground-dark">{detail}</Text>
        ) : null}
      </View>
      {children}
    </View>
  );
}
