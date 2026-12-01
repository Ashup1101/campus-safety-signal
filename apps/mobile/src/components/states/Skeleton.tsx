import { useEffect } from "react";
import { View } from "react-native";
import Animated, {
  useAnimatedStyle,
  useReducedMotion,
  useSharedValue,
  withRepeat,
  withTiming,
} from "react-native-reanimated";
import { motionFor } from "../../motion";

/** A quiet placeholder block. It breathes slowly; under Reduce Motion it holds still. */
export function Skeleton({ className = "h-4 w-full" }: { className?: string }) {
  const reduce = useReducedMotion();
  const pulse = motionFor(reduce).pulse;
  const level = useSharedValue(1);
  useEffect(() => {
    level.value = pulse ? withRepeat(withTiming(0.5, { duration: 900 }), -1, true) : 1;
  }, [pulse, level]);
  const style = useAnimatedStyle(() => ({ opacity: level.value }));
  return <Animated.View style={style} className={`rounded-field bg-muted dark:bg-muted-dark ${className}`} />;
}

/** A skeleton in the place of the map. */
export function SkeletonMap() {
  return (
    <View accessible accessibilityLabel="Loading the map" className="mt-3 h-80 overflow-hidden rounded-card">
      <Skeleton className="h-80 w-full" />
    </View>
  );
}

/** Skeleton rows in the place of an alert list. */
export function SkeletonRows({ rows = 2 }: { rows?: number }) {
  return (
    <View accessible accessibilityLabel="Loading alerts" className="gap-3">
      {Array.from({ length: rows }, (_, i) => (
        <View key={i} className="gap-2 rounded-card bg-card p-4 dark:bg-card-dark">
          <Skeleton className="h-4 w-2/3" />
          <Skeleton className="h-3 w-full" />
        </View>
      ))}
    </View>
  );
}
