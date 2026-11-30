// The short caption under an alert's area sketch: the first two street names, then "and N more".
// Pure (node --test).

export function areaCaption(streets: string[]): string {
  const names = [...new Set(streets.filter((s) => s.trim()))];
  if (names.length <= 2) return names.join(" and ");
  return `${names[0]}, ${names[1]} and ${names.length - 2} more`;
}
