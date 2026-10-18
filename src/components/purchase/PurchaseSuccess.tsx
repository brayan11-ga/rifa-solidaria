import { CheckCircle2, Clock3, XCircle } from "lucide-react";
import { Link } from "react-router-dom";
import { useState } from "react";
import { formatCop, raffleSite, whatsappLink } from "../../config/site";
import type { Order } from "../../types/purchase";
import { canStartNewPurchase } from "../../utils/orderRecovery";
import { formatPublicTicketCode } from "../../utils/ticketCode";
import styles from "./PurchaseSuccess.module.css";

interface Props {
  order: Order;
  statusError: string;
  onBackHome: () => void;
  onNewPurchase: () => void;
}

function formatLocalDate(value: string | null | undefined): string {
  if (!value) return "No disponible";
  const date = new Date(value);
  if (!Number.isFinite(date.getTime())) return "No disponible";
  return new Intl.DateTimeFormat("es-CO", {
    dateStyle: "long",
    timeStyle: "short",
    timeZone: "America/Bogota",
  }).format(date);
}

function statusDetails(order: Order) {
  if (order.status === "RESERVATION") {
    return {
      label: "Reserva pendiente de pago",
      message: "Estos números están apartados temporalmente, pero todavía no participas en el sorteo. Paga y envía el comprobante antes de la fecha límite; solo una vez confirmado el pago serán una participación válida.",
      className: styles.statusPending,
      Icon: Clock3,
    };
  }
  if (order.status === "PENDING_PAYMENT") {
    return {
      label: "Reserva pendiente de pago",
      message: "Tu reserva sigue vigente. Realiza el pago y envía el comprobante antes de que termine el tiempo indicado en las instrucciones.",
      className: styles.statusPending,
      Icon: Clock3,
    };
  }
  if (order.status === "APPROVED") {
    return {
      label: "Pago confirmado · Números asignados oficialmente",
      message: "Confirmamos que recibimos el pago. Tus números quedaron oficialmente asignados a tu nombre.",
      className: styles.statusApproved,
      Icon: CheckCircle2,
    };
  }
  if (order.status === "REJECTED") {
    return {
      label: "Pago rechazado · Números liberados",
      message: "La revisión terminó y el pago no pudo confirmarse. Los números quedaron disponibles. Si ya realizaste el pago o tienes dudas, contáctanos por el WhatsApp de la rifa.",
      className: styles.statusRejected,
      Icon: XCircle,
    };
  }
  if (order.status === "EXPIRED") {
    return {
      label: "Orden vencida · Números liberados",
      message: "El pago no quedó confirmado dentro del período de revisión y los números volvieron a estar disponibles.",
      className: styles.statusExpired,
      Icon: XCircle,
    };
  }
  if (order.status === "CANCELLED") {
    return {
      label: "Orden cancelada",
      message: "Esta orden fue cancelada y sus números ya no están reservados.",
      className: styles.statusExpired,
      Icon: XCircle,
    };
  }
  return {
    label: "Pago pendiente de confirmación",
    message: "¡Listo! Recibimos tu comprobante. Tus números siguen reservados mientras verificamos el pago. El pago todavía no está confirmado, así que aún no participas en el sorteo. No vuelvas a pagar; espera nuestra confirmación. Si aprobamos el pago, los números quedarán oficialmente asignados a tu nombre. Conserva esta boleta para consultar el estado.",
    className: styles.statusPending,
    Icon: Clock3,
  };
}

export function PurchaseSuccess({ order, statusError, onBackHome, onNewPurchase }: Props) {
  const [copyLabel, setCopyLabel] = useState("Copiar código");
  const numbers = order.items.map((item) => item.number);
  const details = statusDetails(order);
  const StatusIcon = details.Icon;
  const showNewPurchaseAction = canStartNewPurchase(order.status);
  const code = formatPublicTicketCode(order);
  const contactUrl = whatsappLink(`Hola, tengo una consulta sobre la boleta ${code} de la Rifa Solidaria.`);

  const copyTicketCode = async () => {
    try {
      await navigator.clipboard.writeText(code);
      setCopyLabel("Código copiado");
    } catch {
      setCopyLabel("Selecciona el código para copiarlo");
    }
  };

  return (
    <section className={styles.container} aria-labelledby="purchase-success-title">
      {statusError && <p className={styles.statusError} role="status">{statusError}</p>}
      <article className={styles.ticket}>
        <header className={styles.header}>
          <p className={styles.eyebrow}>Rifa Solidaria</p>
          <h2 id="purchase-success-title" className={styles.title}>Boleta de participación</h2>
          <div className={styles.codePanel}>
            <span>Código de boleta</span>
            <strong className={styles.orderCode}>{code}</strong>
            <p>Conserva este código para consultar el estado de tu boleta en cualquier momento.</p>
            <button type="button" className={styles.copyButton} onClick={() => void copyTicketCode()}>{copyLabel}</button>
          </div>
        </header>

        <div className={`${styles.status} ${details.className}`} aria-live="polite">
          <StatusIcon size={22} aria-hidden="true" />
          <strong>{details.label}</strong>
        </div>
        <p className={styles.statusMessage}>{details.message}</p>
        {order.status === "PENDING_REVIEW" && order.payment_review_expires_at && (
          <p className={styles.reviewDeadline}>
            Si el pago no se confirma antes del {formatLocalDate(order.payment_review_expires_at)}, la orden vence y los números se liberan.
          </p>
        )}

        <dl className={styles.details}>
          <div className={styles.detail}><dt>Comprador</dt><dd>{order.buyer_name || "No disponible"}</dd></div>
          <div className={styles.detail}><dt>Teléfono</dt><dd>{order.buyer_phone || "No disponible"}</dd></div>
          {order.buyer_email && <div className={styles.detail}><dt>Correo</dt><dd>{order.buyer_email}</dd></div>}
          <div className={styles.detail}><dt>Fecha de compra</dt><dd>{formatLocalDate(order.created_at)}</dd></div>
          <div className={styles.detail}><dt>Cantidad</dt><dd>{numbers.length} {numbers.length === 1 ? "número" : "números"}</dd></div>
          <div className={styles.detail}><dt>Valor total</dt><dd>{formatCop(order.total_amount)}</dd></div>
        </dl>

        <section className={styles.numbers} aria-label="Números de la orden">
          <h3>Tus números</h3>
          <ul>
            {numbers.map((number) => <li key={number}>{number}</li>)}
          </ul>
        </section>

        <footer className={styles.drawInfo}>
          <p><span>Fecha del sorteo</span><strong>{raffleSite.drawDate}</strong></p>
          <p><span>Resultado de referencia</span><strong>{raffleSite.lottery}</strong></p>
          <p className={styles.disclaimer}>Esta boleta informa el estado de la orden. Solo la confirmación administrativa acredita que el pago fue aprobado.</p>
        </footer>
      </article>

      <div className={styles.actions}>
        {showNewPurchaseAction && (
          <button type="button" className={styles.button} onClick={onNewPurchase}>Elegir nuevos números</button>
        )}
        <button type="button" className={styles.secondaryButton} onClick={() => window.print()}>Guardar / imprimir boleta</button>
        <a href={contactUrl} target="_blank" rel="noopener noreferrer" className={styles.secondaryButton}>Contactar por WhatsApp</a>
        <Link to="/consultar-boleta" className={styles.secondaryButton}>Consultar una boleta</Link>
        <Link to="/numeros-disponibles" className={styles.secondaryButton}>Consultar números disponibles</Link>
        <button type="button" className={styles.textButton} onClick={onBackHome}>Volver al inicio</button>
      </div>
    </section>
  );
}
