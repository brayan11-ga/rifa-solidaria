import styles from "./NumberBlockNavigation.module.css";

interface Props {
  blockIndex: number;
  onChange: (blockIndex: number) => void;
}

export function NumberBlockNavigation({ blockIndex, onChange }: Props) {
  const start = 100 + blockIndex * 100;
  const end = Math.min(start + 99, 999);
  const pageCount = 9;

  return (
    <nav className={styles.navigation} aria-label="Bloques de números">
      <button type="button" onClick={() => onChange(blockIndex - 1)} disabled={blockIndex === 0}>
        ← Anteriores
      </button>
      <span aria-live="polite">Números {start}–{end}</span>
      <button type="button" onClick={() => onChange(blockIndex + 1)} disabled={blockIndex === pageCount - 1}>
        Siguientes →
      </button>
    </nav>
  );
}
