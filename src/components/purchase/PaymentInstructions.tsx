import { useState } from "react";
import { Link } from "react-router-dom";
import { Check, ClipboardCopy } from "lucide-react";
import { formatCop, raffleSite } from "../../config/site";
import { formatCountdown } from "../../utils/countdown";
import styles from "./PaymentInstructions.module.css";

interface Props {
  numbers: string[];
  totalAmount: number;
  publicCode: string;
  expiresAt: string | null;
  reserveForLater: boolean;
  secondsLeft: number;
  isVerifying: boolean;
  verificationError: string;
  onRetryVerification: () => void;
}

export function PaymentInstructions({
  numbers,
  totalAmount,
  publicCode,
  expiresAt,
  reserveForLater,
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
  const reservationDeadline = expiresAt
    ? new Intl.DateTimeFormat("es-CO", {
        dateStyle: "long",
        timeStyle: "short",
        timeZone: "America/Bogota",
      }).format(new Date(expiresAt))
    : `el cierre del ${raffleSite.drawDate} (hora de Colombia)`;

  return (
    <section className={styles.container} aria-labelledby="payment-title">
      <h2 id="payment-title" className={styles.title}>{reserveForLater ? "Tus números están reservados" : "Completa el pago de tus números"}</h2>
      {reserveForLater && (
        <div className={styles.reservationNotice} role="status">
          <strong>Reservar no significa participar.</strong>
          <p>Hasta que confirmemos tu pago, tus números no participan en el sorteo. Realiza el pago y envía el comprobante antes de la fecha límite indicada abajo.</p>
        </div>
      )}
      {reserveForLater && (
        <div className={styles.ticketCode}>
          <span>Código para consultar tu boleta</span>
          <strong>{publicCode}</strong>
          <small>Guarda este código. Puedes usarlo para consultar el estado de la reserva.</small>
        </div>
      )}

      <section className={styles.step} aria-labelledby="reservation-step-title">
        <span className={styles.stepNumber}>1</span>
        <div className={styles.stepContent}>
          <h3 id="reservation-step-title">Revisa tu reserva</h3>
          <dl className={styles.summary}>
            <div><dt>Números</dt><dd>{numbers.join(" · ")}</dd></div>
            <div><dt>Cantidad</dt><dd>{numbers.length} {numbers.length === 1 ? "número" : "números"}</dd></div>
            <div><dt>Total exacto</dt><dd>{formatCop(totalAmount)}</dd></div>
          </dl>
          {reserveForLater ? (
            <p className={styles.expiration} role="status" aria-live="polite">
              <strong>Reserva válida hasta el {reservationDeadline} (hora de Colombia).</strong>
              {isVerifying && <span> Estamos verificando el estado de la reserva.</span>}
            </p>
          ) : (
            <p className={styles.expiration} role="status" aria-live="polite">
              <strong>Tiempo para pagar y enviar el comprobante: {formattedTime}</strong>
              {isVerifying && <span> Estamos verificando el estado de la reserva.</span>}
            </p>
          )}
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
      <Link to="/numeros-disponibles" className={styles.availabilityLink}>
        Consultar los números disponibles
      </Link>
    </section>
  );
}
