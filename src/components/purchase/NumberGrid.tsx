import type { RaffleNumber } from "../../types/purchase";
import styles from "./NumberGrid.module.css";

interface Props {
  numbers: RaffleNumber[];
  selectedNumbers: string[];
  selectionLimitReached?: boolean;
  onSelect: (number: string, status: RaffleNumber["status"]) => void;
  ariaLabel?: string;
}

const statusLabels: Record<RaffleNumber["status"], string> = {
  AVAILABLE: "disponible",
  RESERVED: "reservado",
  SOLD: "vendido",
};

export function NumberGrid({ numbers, selectedNumbers, selectionLimitReached = false, onSelect, ariaLabel = "Números de la rifa" }: Props) {
  return (
    <div className={styles.grid} role="group" aria-label={ariaLabel}>
      {numbers.map((number) => {
        const isSelected = selectedNumbers.includes(number.number);
        return (
          <button
            key={number.id}
            type="button"
            className={`${styles.numberButton} ${styles[number.status.toLowerCase()]} ${isSelected ? styles.selected : ""}`}
            onClick={() => onSelect(number.number, number.status)}
            disabled={(number.status !== "AVAILABLE" && !isSelected) || (selectionLimitReached && !isSelected)}
            aria-pressed={isSelected}
            aria-label={`Número ${number.number}, ${isSelected ? "seleccionado" : statusLabels[number.status]}`}
          >
            {number.number}
          </button>
        );
      })}
    </div>
  );
}
