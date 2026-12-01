import * as Haptics from "expo-haptics";
import type { ReactNode } from "react";
import { ActivityIndicator, Pressable, Text } from "react-native";
import Animated, { useAnimatedStyle, useReducedMotion, useSharedValue, withSpring } from "react-native-reanimated";
import { buttonStyle, type ButtonSize, type ButtonVariant } from "../../buttonStyle";
import { MOTION, motionFor } from "../../motion";

// Press feedback (apple-design): scale down the moment a finger lands, spring back on release,
// critically damped (motion.ts). Reduce Motion keeps the button still; the haptic stays.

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
    scale.value = withSpring(motionFor(reduce).pressScale, MOTION.spring.press);
    Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Light).catch(() => {}); // none in the Simulator
  };
  const up = () => {
    scale.value = withSpring(1, MOTION.spring.press);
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
