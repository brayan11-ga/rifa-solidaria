import type { NumberStatus, RaffleNumber } from "../types/purchase";

export type NumberStatusCounts = Record<NumberStatus, number>;

export function getNumberBlock(numbers: RaffleNumber[], blockIndex: number): RaffleNumber[] {
  const blockStart = 100 + blockIndex * 100;
  return numbers.filter((item) => {
    const value = Number(item.number);
    return value >= blockStart && value < blockStart + 100;
  });
}

export function countNumberStatuses(numbers: RaffleNumber[]): NumberStatusCounts {
  return numbers.reduce<NumberStatusCounts>((counts, item) => {
    counts[item.status] += 1;
    return counts;
  }, { AVAILABLE: 0, RESERVED: 0, SOLD: 0 });
}
