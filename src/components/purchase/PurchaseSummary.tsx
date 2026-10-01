import { formatCop } from "../../config/site";
import styles from "./PurchaseSummary.module.css";

interface Props {
  count: number;
  numbers: string[];
  total: number;
  onContinue: () => void;
}

export function PurchaseSummary({ count, numbers, total, onContinue }: Props) {
  const displayedNumbers = numbers.slice(0, 4).join(" · ");
  const additionalCount = Math.max(0, numbers.length - 4);

  return (
    <div className={styles.summaryBar} data-active={count > 0} role="region" aria-label="Resumen de compra">
      <div className={styles.info} aria-live="polite">
        <strong>{count} número{count === 1 ? "" : "s"} seleccionado{count === 1 ? "" : "s"}</strong>
        <span className={styles.numbers}>
          {displayedNumbers || "Elige al menos un número"}
          {additionalCount > 0 ? ` · +${additionalCount}` : ""}
        </span>
        <span className={styles.total}>{formatCop(total)}</span>
      </div>
      <button type="button" className={styles.continueButton} onClick={onContinue} disabled={count === 0}>
        Continuar
      </button>
    </div>
  );
}
