import type { ReactNode } from "react";
import { Text, View } from "react-native";
import { cardStyle, type CardVariant } from "../../cardStyle";
import { Stripe } from "../Scoreboard";

/** The one card: default (primary content), calm (secondary, outlined) or live (a live alert:
 * stripe + "Live" word + the caller's header, in the alert's own tone, never colour alone). */
export function Card({
  variant = "default",
  dark = false,
  title,
  header,
  trailing,
  tone,
  className = "",
  accessibilityLabel,
  children,
}: {
  variant?: CardVariant;
  dark?: boolean;
  title?: string;
  header?: ReactNode;
  trailing?: ReactNode;
  tone?: { accent: string; soft: string };
  className?: string;
  accessibilityLabel?: string;
  children?: ReactNode;
}) {
  const look = cardStyle(variant);
  const toned = variant === "live" && tone ? { borderColor: tone.accent, backgroundColor: tone.soft } : undefined;
  return (
    <View accessibilityLabel={accessibilityLabel} className={`${look.container} ${className}`} style={toned}>
      {look.stripe && <Stripe dark={dark} />}
      <View className={look.body}>
        {(title || header || look.liveWord || trailing) && (
          <View className="mb-2 flex-row items-center gap-2">
            {header}
            {title && (
              <Text accessibilityRole="header" className="flex-1 text-label text-foreground dark:text-foreground-dark">
                {title}
              </Text>
            )}
            {look.liveWord && (
              <View
                className="flex-row items-center rounded-pill border px-2 py-0.5"
                style={tone ? { borderColor: tone.accent } : undefined}
              >
                <Text className="text-caption font-semibold" style={tone ? { color: tone.accent } : undefined}>
                  {look.liveWord}
                </Text>
              </View>
            )}
            {trailing && <View className="ml-auto">{trailing}</View>}
          </View>
        )}
        {children}
      </View>
    </View>
  );
}
