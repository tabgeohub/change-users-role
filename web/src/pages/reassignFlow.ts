import type { ContentItem } from "../types";

export type ItemReassignStep = {
  key: "grouped" | "plain";
  ids: string[];
  label: string;
};

export function splitItemsByGroups(items: ContentItem[], selectedIds: string[]) {
  const wanted = new Set(selectedIds);
  const withGroups: string[] = [];
  const withoutGroups: string[] = [];
  for (const item of items) {
    if (!wanted.has(item.id)) continue;
    if ((item.groups || []).length > 0) withGroups.push(item.id);
    else withoutGroups.push(item.id);
  }
  return { withGroups, withoutGroups };
}

/** Group-shared items first, then items with no group. */
export function itemReassignSteps(items: ContentItem[], selectedIds: string[]): ItemReassignStep[] {
  const { withGroups, withoutGroups } = splitItemsByGroups(items, selectedIds);
  const steps: ItemReassignStep[] = [];
  if (withGroups.length) {
    steps.push({
      key: "grouped",
      ids: withGroups,
      label: `${withGroups.length} item${withGroups.length === 1 ? "" : "s"} shared to a group`,
    });
  }
  if (withoutGroups.length) {
    steps.push({
      key: "plain",
      ids: withoutGroups,
      label: `${withoutGroups.length} item${withoutGroups.length === 1 ? "" : "s"} with no group`,
    });
  }
  return steps;
}

export function stepProgress(index: number, total: number) {
  if (total <= 1) return "";
  return `Step ${index + 1} of ${total}: `;
}
