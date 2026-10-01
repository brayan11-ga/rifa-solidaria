import { useEffect, useState } from "react";
import { Check, ClipboardCopy } from "lucide-react";
import { formatCop, raffleSite } from "../../config/site";
import styles from "./PaymentInstructions.module.css";

interface Props {
  totalAmount: number;
  expiresAt: string | null;
}

function remainingTime(expiresAt: string | null): number {
  if (!expiresAt) return 0;
  return Math.max(0, Math.floor((Date.parse(expiresAt) - Date.now()) / 1000));
}

export function PaymentInstructions({ totalAmount, expiresAt }: Props) {
  const [copied, setCopied] = useState(false);
  const [copyError, setCopyError] = useState(false);
  const [secondsLeft, setSecondsLeft] = useState(() => remainingTime(expiresAt));

  useEffect(() => {
    const update = () => setSecondsLeft(remainingTime(expiresAt));
    update();
    const timer = window.setInterval(update, 1000);
    return () => window.clearInterval(timer);
  }, [expiresAt]);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(raffleSite.daviplataNumber);
      setCopied(true);
      setCopyError(false);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      setCopyError(true);
    }
  };

  const minutes = Math.floor(secondsLeft / 60).toString().padStart(2, "0");
  const seconds = (secondsLeft % 60).toString().padStart(2, "0");

  return (
    <section className={styles.container} aria-labelledby="payment-title">
      <h2 id="payment-title" className={styles.title}>Realiza el pago</h2>
      <p className={styles.info}>Tus números quedan reservados durante 15 minutos.</p>
      <p className={styles.total}>Total a pagar: <strong>{formatCop(totalAmount)}</strong></p>
      <p className={`${styles.expiration} ${secondsLeft === 0 ? styles.expired : ""}`} role="status" aria-live="polite">
        {secondsLeft > 0 ? `Tiempo restante para enviar el comprobante: ${minutes}:${seconds}` : "La reserva venció. Vuelve a elegir números disponibles."}
      </p>
      <div className={styles.daviplataBox}>
        <strong className={styles.daviplataLabel}>DaviPlata</strong>
        <p className={styles.daviplataNumber}>{raffleSite.daviplataNumber}</p>
        <button type="button" className={styles.copyButton} onClick={handleCopy}>
          {copied ? <><Check size={16} aria-hidden="true" /> Copiado</> : <><ClipboardCopy size={16} aria-hidden="true" /> Copiar número</>}
        </button>
        {copyError && <p className={styles.copyFeedback} role="status">No se pudo copiar; puedes escribir el número manualmente.</p>}
      </div>
      <ol className={styles.steps}>
        <li>Envía el valor exacto a DaviPlata.</li>
        <li>Guarda el comprobante del pago.</li>
        <li>Sube el comprobante antes de que termine la reserva.</li>
      </ol>
    </section>
  );
}
