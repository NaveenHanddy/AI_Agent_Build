import type { ItemType } from "../api/types";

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
