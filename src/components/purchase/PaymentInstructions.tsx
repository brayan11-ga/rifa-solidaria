import { useState } from "react";
import { Check, ClipboardCopy } from "lucide-react";
import { formatCop, raffleSite } from "../../config/site";
import { formatCountdown } from "../../utils/countdown";
import styles from "./PaymentInstructions.module.css";

interface Props {
  numbers: string[];
  totalAmount: number;
  secondsLeft: number;
  isVerifying: boolean;
  verificationError: string;
  onRetryVerification: () => void;
}

export function PaymentInstructions({
  numbers,
  totalAmount,
  secondsLeft,
  isVerifying,
  verificationError,
  onRetryVerification,
}: Props) {
  const [copied, setCopied] = useState(false);
  const [copyError, setCopyError] = useState(false);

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

  const formattedTime = formatCountdown(secondsLeft);

  return (
    <section className={styles.container} aria-labelledby="payment-title">
      <h2 id="payment-title" className={styles.title}>Completa tu reserva</h2>

      <section className={styles.step} aria-labelledby="reservation-step-title">
        <span className={styles.stepNumber}>1</span>
        <div className={styles.stepContent}>
          <h3 id="reservation-step-title">Revisa tu reserva</h3>
          <dl className={styles.summary}>
            <div><dt>Números</dt><dd>{numbers.join(" · ")}</dd></div>
            <div><dt>Cantidad</dt><dd>{numbers.length} {numbers.length === 1 ? "número" : "números"}</dd></div>
            <div><dt>Total exacto</dt><dd>{formatCop(totalAmount)}</dd></div>
          </dl>
          <p className={styles.expiration} role="status" aria-live="polite">
            <strong>Tiempo restante para enviar el comprobante: {formattedTime}</strong>
            {isVerifying && <span> Estamos verificando el estado de la reserva.</span>}
          </p>
          {verificationError && (
            <div className={styles.verificationError} role="alert">
              <p>{verificationError}</p>
              <button type="button" onClick={onRetryVerification}>Volver a verificar</button>
            </div>
          )}
        </div>
      </section>

      <section className={styles.step} aria-labelledby="payment-step-title">
        <span className={styles.stepNumber}>2</span>
        <div className={styles.stepContent}>
          <h3 id="payment-step-title">Realiza el pago</h3>
          <div className={styles.paymentOptions}>
            <div className={styles.paymentOption}>
              <strong>DaviPlata</strong>
              <span>Número</span>
              <p className={styles.paymentNumber}>{raffleSite.daviplataNumber}</p>
            </div>
            <div className={styles.paymentOption}>
              <strong>Bre-B</strong>
              <span>Transferencia mediante Llave</span>
              <p className={styles.paymentNumber}>{raffleSite.daviplataNumber}</p>
              <small>Usa este número como Llave. Bre-B es una transferencia mediante Llave, no una cuenta bancaria.</small>
            </div>
          </div>
          <button type="button" className={styles.copyButton} onClick={handleCopy}>
            {copied ? <><Check size={16} aria-hidden="true" /> Número copiado</> : <><ClipboardCopy size={16} aria-hidden="true" /> Copiar número / Llave</>}
          </button>
          {copyError && <p className={styles.copyFeedback} role="status">No se pudo copiar; puedes escribir el número o Llave manualmente.</p>}
          <ul className={styles.checks}>
            <li>Verifica cuidadosamente el número o la Llave.</li>
            <li>Antes de confirmar, verifica el nombre del destinatario que muestra tu aplicación.</li>
            <li>Envía el valor exacto de tu reserva: <strong>{formatCop(totalAmount)}</strong>.</li>
          </ul>
        </div>
      </section>

      <section className={styles.step} aria-labelledby="proof-step-title">
        <span className={styles.stepNumber}>3</span>
        <div className={styles.stepContent}>
          <h3 id="proof-step-title">Guarda el comprobante</h3>
          <p>Después de pagar, conserva el comprobante que genere DaviPlata o Bre-B. Comprueba que corresponda a este pago y que se pueda leer.</p>
        </div>
      </section>
    </section>
  );
}
