import type { RaffleNumber } from "../types/purchase";

export function toggleNumberSelection(
  current: string[],
  number: string,
  status: RaffleNumber["status"],
  maximum: number,
): string[] {
  if (current.includes(number)) return current.filter((item) => item !== number);
  if (status !== "AVAILABLE" || current.length >= maximum) return current;
  return [...current, number];
}
