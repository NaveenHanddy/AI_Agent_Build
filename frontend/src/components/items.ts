import type { Item, ItemType } from "../api/types";

export const TYPE_LABELS: [ItemType, string][] = [
  ["functional", "Functional requirements"],
  ["non_functional", "Non-functional requirements"],
  ["business_rule", "Business rules"],
  ["technical", "Technical requirements"],
];

export const TYPE_NAMES: Record<ItemType, string> = {
  functional: "Functional",
  non_functional: "Non-functional",
  business_rule: "Business rule",
  technical: "Technical",
};

/** True for an active non-functional requirement that still needs a metric and target (task 15). */
export function needsTarget(item: Pick<Item, "type" | "status" | "metric" | "target">): boolean {
  return item.type === "non_functional" && item.status === "active" && !(item.metric.trim() && item.target.trim());
}

/** "p95 page load time: 2 seconds" */
export function formatTarget(item: Pick<Item, "metric" | "target" | "unit">): string {
  return `${item.metric}: ${[item.target, item.unit].filter(Boolean).join(" ")}`;
}
