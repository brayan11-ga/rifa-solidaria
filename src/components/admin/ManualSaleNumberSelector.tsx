import { useState } from "react";
import type { RaffleNumber } from "../../types/purchase";
import { NumberBlockNavigation } from "../purchase/NumberBlockNavigation";
import { NumberGrid } from "../purchase/NumberGrid";
import selectorStyles from "../purchase/NumberSelector.module.css";
import styles from "../../pages/admin/Admin.module.css";

interface Props {
  numbers: RaffleNumber[];
  selectedNumbers: string[];
  onSelect: (number: string) => void;
  maxNumbers?: number;
  purpose?: "sale" | "reservation";
}

export function ManualSaleNumberSelector({ numbers, selectedNumbers, onSelect, maxNumbers, purpose = "sale" }: Props) {
  const [blockIndex, setBlockIndex] = useState(0);
  const blockStart = 100 + blockIndex * 100;
  const blockNumbers = numbers.filter((number) => {
    const value = Number(number.number);
    return value >= blockStart && value < blockStart + 100;
  });

  return (
    <section aria-labelledby="manual-numbers-title">
      <h1 id="manual-numbers-title" className={styles.pageTitle}>{purpose === "reservation" ? "Elige los números del apartado" : "Elige los números de la venta"}</h1>
      <p className={styles.helperText}>Selecciona solo los que aparecen como disponibles. Puedes volver a otro bloque sin perder tu selección.</p>
      {maxNumbers && <p className={styles.helperText}>{purpose === "reservation" ? `Puedes apartar hasta ${maxNumbers} números.` : `Puedes asociar hasta ${maxNumbers} números.`} {selectedNumbers.length >= maxNumbers ? "Llegaste al límite; quita uno para elegir otro." : ""}</p>}
      <ul className={`${selectorStyles.legend} ${styles.manualLegend}`} aria-label="Estado de los números">
        <li><span className={selectorStyles.availableSwatch} /> Disponible</li>
        <li><span className={selectorStyles.selectedSwatch} /> Seleccionado</li>
        <li><span className={selectorStyles.reservedSwatch} /> Reservado</li>
        <li><span className={selectorStyles.soldSwatch} /> Vendido</li>
      </ul>
      <NumberBlockNavigation blockIndex={blockIndex} onChange={setBlockIndex} />
      <NumberGrid
        numbers={blockNumbers}
        selectedNumbers={selectedNumbers}
        selectionLimitReached={typeof maxNumbers === "number" && selectedNumbers.length >= maxNumbers}
        onSelect={(number, currentStatus) => { if (currentStatus === "AVAILABLE" || selectedNumbers.includes(number)) onSelect(number); }}
        ariaLabel={`Números del ${blockStart} al ${Math.min(blockStart + 99, 999)}`}
      />
      <div className={styles.manualSelectionSummary} aria-live="polite">
        <strong>{selectedNumbers.length === 1 ? "1 número seleccionado" : `${selectedNumbers.length} números seleccionados`}</strong>
        {selectedNumbers.length > 0 && <span>{[...selectedNumbers].sort().join(", ")}</span>}
      </div>
    </section>
  );
}
