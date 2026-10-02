import { useState, type Dispatch, type SetStateAction } from "react";
import type { RaffleNumber } from "../../types/purchase";
import { MAX_ORDER_NUMBERS } from "../../config/purchase";
import { toggleNumberSelection } from "../../utils/numberSelection";
import styles from "./NumberSelector.module.css";
import { NumberGrid } from "./NumberGrid";
import { NumberBlockNavigation } from "./NumberBlockNavigation";
import { PurchaseSummary } from "./PurchaseSummary";

type Filter = "ALL" | "AVAILABLE" | "SELECTED";
type StepSetter = Dispatch<SetStateAction<1 | 2 | 3 | 4>>;

interface Props {
  numbers: RaffleNumber[];
  selectedNumbers: string[];
  setSelectedNumbers: Dispatch<SetStateAction<string[]>>;
  setStep: StepSetter;
  pricePerNumber: number;
}

export function NumberSelector({
  numbers,
  selectedNumbers,
  setSelectedNumbers,
  setStep,
  pricePerNumber,
}: Props) {
  const [searchTerm, setSearchTerm] = useState("");
  const [filter, setFilter] = useState<Filter>("ALL");
  const [blockIndex, setBlockIndex] = useState(0);

  const handleSelect = (number: string, status: RaffleNumber["status"]) => {
    setSelectedNumbers((current) => toggleNumberSelection(current, number, status, MAX_ORDER_NUMBERS));
  };

  const blockStart = 100 + blockIndex * 100;
  const blockNumbers = numbers.filter((number) => {
    const value = Number(number.number);
    return value >= blockStart && value < blockStart + 100;
  });
  const filteredNumbers = blockNumbers.filter((number) => {
    const matchesSearch = number.number.includes(searchTerm.trim());
    const matchesFilter =
      filter === "ALL" ||
      (filter === "AVAILABLE" && number.status === "AVAILABLE") ||
      (filter === "SELECTED" && selectedNumbers.includes(number.number));
    return matchesSearch && matchesFilter;
  });

  return (
    <section className={styles.container} aria-labelledby="number-selector-title">
      <h1 id="number-selector-title" className={styles.title}>Elige tus números</h1>
      <p className={styles.description}>
        Cada número cuesta <strong>{pricePerNumber.toLocaleString("es-CO")} COP</strong>.
        Elige hasta {MAX_ORDER_NUMBERS} números disponibles.
      </p>

      <div className={styles.controls}>
        <label className={styles.searchLabel} htmlFor="number-search">Buscar número</label>
        <input
          id="number-search"
          type="search"
          inputMode="numeric"
          maxLength={3}
          placeholder="Por ejemplo, 582"
          value={searchTerm}
          onChange={(event) => {
            const value = event.target.value.replace(/\D/g, "").slice(0, 3);
            setSearchTerm(value);
            if (value.length === 3 && Number(value) >= 100 && Number(value) <= 999) {
              setBlockIndex(Math.floor((Number(value) - 100) / 100));
            }
          }}
          className={styles.search}
        />
        <div className={styles.filterGroup} role="group" aria-label="Filtrar números">
          {([
            ["ALL", "Todos"],
            ["AVAILABLE", "Disponibles"],
            ["SELECTED", "Seleccionados"],
          ] as const).map(([value, label]) => (
            <button
              key={value}
              type="button"
              className={filter === value ? styles.activeFilter : styles.filterButton}
              aria-pressed={filter === value}
              onClick={() => setFilter(value)}
            >
              {label}
            </button>
          ))}
        </div>
      </div>

      <ul className={styles.legend} aria-label="Estados de los números">
        <li><span className={styles.availableSwatch} /> Disponible</li>
        <li><span className={styles.selectedSwatch} /> Seleccionado</li>
        <li><span className={styles.reservedSwatch} /> Reservado</li>
        <li><span className={styles.soldSwatch} /> Vendido</li>
      </ul>

      <NumberBlockNavigation blockIndex={blockIndex} onChange={setBlockIndex} />

      <p className={styles.selectionLimit} role="status" aria-live="polite">
        {selectedNumbers.length >= MAX_ORDER_NUMBERS
          ? `Alcanzaste el máximo de ${MAX_ORDER_NUMBERS} números. Quita uno si quieres elegir otro.`
          : `Puedes elegir hasta ${MAX_ORDER_NUMBERS} números. ${selectedNumbers.length} de ${MAX_ORDER_NUMBERS} seleccionados.`}
      </p>

      {filteredNumbers.length === 0 ? (
        <p className={styles.empty} role="status">No hay números que coincidan en este bloque.</p>
      ) : (
        <NumberGrid
          numbers={filteredNumbers}
          selectedNumbers={selectedNumbers}
          selectionLimitReached={selectedNumbers.length >= MAX_ORDER_NUMBERS}
          onSelect={handleSelect}
          ariaLabel={`Números del ${blockStart} al ${Math.min(blockStart + 99, 999)}`}
        />
      )}

      <PurchaseSummary
        count={selectedNumbers.length}
        numbers={selectedNumbers}
        total={selectedNumbers.length * pricePerNumber}
        onContinue={() => setStep(2)}
      />
    </section>
  );
}
