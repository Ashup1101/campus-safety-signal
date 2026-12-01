// Motion presets (v20, apple-design): one place for the app's springs, and one rule for Reduce
// Motion. Springs are critically damped (no bounce); with Reduce Motion on nothing scales, slides or
// pulses (sheets fade, the live dot stays still). Pure, so node --test checks it.

export const MOTION = {
  spring: {
    press: { damping: 30, stiffness: 225, mass: 1 }, // ratio 1.0: fast, no overshoot
  },
  pressScale: 0.97,
} as const;

export function motionFor(reduce: boolean) {
  return {
    pressScale: reduce ? 1 : MOTION.pressScale,
    sheet: (reduce ? "fade" : "slide") as "fade" | "slide",
    pulse: !reduce,
  };
}
