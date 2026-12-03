import { Pressable, Text, View } from "react-native";
import { LAYERS, type MapLayer } from "../mapLayers";

/** Activity | Busy now | Weather: one labelled control above the map; the selected one is announced. */
export function LayerSwitch({ layer, onChange }: { layer: MapLayer; onChange: (layer: MapLayer) => void }) {
  return (
    <View accessibilityRole="tablist" className="mt-3 flex-row rounded-full bg-muted p-1 dark:bg-muted-dark">
      {LAYERS.map(({ id, label, hint }) => (
        <Pressable
          key={id}
          accessibilityRole="tab"
          accessibilityState={{ selected: id === layer }}
          accessibilityHint={hint}
          onPress={() => onChange(id)}
          className={`min-h-11 flex-1 items-center justify-center rounded-full px-3 ${id === layer ? "bg-card dark:bg-card-dark" : ""}`}
        >
          <Text className={`text-sm text-foreground dark:text-foreground-dark ${id === layer ? "font-semibold" : ""}`}>{label}</Text>
        </Pressable>
      ))}
    </View>
  );
}
