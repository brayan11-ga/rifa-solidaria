import { api } from "../api";
import type { RaffleNumber } from "../types/purchase";

export async function getRaffleNumbers(raffleId: number): Promise<RaffleNumber[]> {
  const response = await api.get<RaffleNumber[]>(`/raffles/${raffleId}/numbers`);
  return response.data;
}
