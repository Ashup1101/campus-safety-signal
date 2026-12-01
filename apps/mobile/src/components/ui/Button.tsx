import * as Haptics from "expo-haptics";
import type { ReactNode } from "react";
import { ActivityIndicator, Pressable, Text } from "react-native";
import Animated, { useAnimatedStyle, useReducedMotion, useSharedValue, withSpring } from "react-native-reanimated";
import { buttonStyle, type ButtonSize, type ButtonVariant } from "../../buttonStyle";

// Press feedback (apple-design): scale to 0.97 the moment a finger lands, spring back on release,
// critically damped (no bounce). Reduce Motion keeps the button still; the haptic stays.
const PRESS_SCALE = 0.97;
const PRESS_SPRING = { damping: 30, stiffness: 600, mass: 1 };

/** The one button: primary, secondary, quiet or danger; sm, md or lg (all at least 44 pt). */
export function Button({
  title,
  onPress,
  variant = "primary",
  size = "md",
  disabled = false,
  loading = false,
  full = false,
  icon,
  accessibilityLabel,
  accessibilityHint,
}: {
  title: string;
  onPress: () => void;
  variant?: ButtonVariant;
  size?: ButtonSize;
  disabled?: boolean;
  loading?: boolean;
  full?: boolean;
  icon?: ReactNode;
  accessibilityLabel?: string;
  accessibilityHint?: string;
}) {
  const look = buttonStyle({ variant, size, disabled, loading, full });
  const reduce = useReducedMotion();
  const scale = useSharedValue(1);
  const pressStyle = useAnimatedStyle(() => ({ transform: [{ scale: scale.value }] }));
  const down = () => {
    if (!look.pressable) return;
    if (!reduce) scale.value = withSpring(PRESS_SCALE, PRESS_SPRING);
    Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Light).catch(() => {}); // none in the Simulator
  };
  const up = () => {
    scale.value = withSpring(1, PRESS_SPRING);
  };
  return (
    <Animated.View style={[pressStyle, full ? { alignSelf: "stretch" } : null]}>
      <Pressable
        accessibilityRole="button"
        accessibilityLabel={accessibilityLabel ?? title}
        accessibilityHint={accessibilityHint}
        accessibilityState={{ disabled: !look.pressable, busy: loading }}
        disabled={!look.pressable}
        onPress={onPress}
        onPressIn={down}
        onPressOut={up}
        className={look.container}
      >
        {loading ? <ActivityIndicator size="small" /> : icon}
        <Text className={look.text}>{title}</Text>
      </Pressable>
    </Animated.View>
  );
}
