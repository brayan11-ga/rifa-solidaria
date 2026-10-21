export const raffleSite = {
  id: Number(import.meta.env.VITE_RAFFLE_ID || 1),
  pricePerNumberCop: 10_000,
  drawDay: "12",
  drawMonth: "NOVIEMBRE 2026",
  drawDate: "12 de noviembre de 2026",
  lottery: "Lotería de Bogotá",
  mainPrizeCop: 1_000_000,
  daviplataNumber: "3123785250",
  privacyPolicyVersion: "v1",
  whatsappNumber: "573123785250",
};

export function whatsappLink(message: string): string {
  return `https://wa.me/${raffleSite.whatsappNumber}?text=${encodeURIComponent(message)}`;
}

export function formatCop(amount: number): string {
  const formatted = new Intl.NumberFormat("es-CO", {
    style: "currency",
    currency: "COP",
    maximumFractionDigits: 0,
  }).format(amount);
  return `${formatted} COP`;
}
