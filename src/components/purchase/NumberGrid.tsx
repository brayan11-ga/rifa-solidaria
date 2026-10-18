import type { RaffleNumber } from "../../types/purchase";
import styles from "./NumberGrid.module.css";

interface Props {
  numbers: RaffleNumber[];
  selectedNumbers: string[];
  selectionLimitReached?: boolean;
  onSelect?: (number: string, status: RaffleNumber["status"]) => void;
  readOnly?: boolean;
  ariaLabel?: string;
}

const statusLabels: Record<RaffleNumber["status"], string> = {
  AVAILABLE: "disponible",
  RESERVED: "reservado",
  SOLD: "vendido",
};

const statusInitials: Record<RaffleNumber["status"], string> = {
  AVAILABLE: "D",
  RESERVED: "A",
  SOLD: "V",
};

export function NumberGrid({ numbers, selectedNumbers, selectionLimitReached = false, onSelect, readOnly = false, ariaLabel = "Números de la rifa" }: Props) {
  return (
    <div className={styles.grid} role="group" aria-label={ariaLabel}>
      {numbers.map((number) => {
        const isSelected = selectedNumbers.includes(number.number);
        return (
          <button
            key={number.id}
            type="button"
            className={`${styles.numberButton} ${styles[number.status.toLowerCase()]} ${isSelected ? styles.selected : ""} ${readOnly ? styles.readOnly : ""}`}
            onClick={readOnly ? undefined : () => onSelect?.(number.number, number.status)}
            disabled={readOnly || (number.status !== "AVAILABLE" && !isSelected) || (selectionLimitReached && !isSelected)}
            aria-pressed={readOnly ? undefined : isSelected}
            aria-label={`Número ${number.number}, ${isSelected ? "seleccionado" : statusLabels[number.status]}`}
          >
            <span>{number.number}</span>
            {readOnly && <small className={styles.statusInitial} aria-hidden="true">{statusInitials[number.status]}</small>}
          </button>
        );
      })}
    </div>
  );
}
