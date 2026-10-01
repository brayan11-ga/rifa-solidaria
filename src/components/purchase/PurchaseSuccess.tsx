import { CheckCircle2 } from "lucide-react";
import { formatCop, whatsappLink } from "../../config/site";
import type { Order } from "../../types/purchase";
import styles from "./PurchaseSuccess.module.css";

interface Props {
  order: Order;
  onBackHome: () => void;
}

export function PurchaseSuccess({ order, onBackHome }: Props) {
  const numbers = order.items.map((item) => item.number).join(" · ");
  const contactUrl = whatsappLink(`Hola, envié el comprobante de mi orden #${order.id} para la Rifa Solidaria. Números: ${numbers}.`);

  return (
    <section className={styles.container} aria-labelledby="purchase-success-title" role="status">
      <div className={styles.icon}><CheckCircle2 size={56} aria-hidden="true" /></div>
      <h2 id="purchase-success-title" className={styles.title}>Solicitud recibida</h2>
      <div className={styles.summary}>
        <p className={styles.summaryItem}><span className={styles.label}>Orden</span><strong className={styles.value}>#{order.id}</strong></p>
        <p className={styles.summaryItem}><span className={styles.label}>Números</span><strong className={styles.value}>{numbers}</strong></p>
        <p className={styles.summaryItem}><span className={styles.label}>Total</span><strong className={styles.value}>{formatCop(order.total_amount)}</strong></p>
      </div>
      <p className={styles.status}>Estado: pendiente de revisión del pago</p>
      <p className={styles.description}>Conserva el comprobante. Confirmaremos el pago y los números cuando terminemos la revisión.</p>
      <div className={styles.actions}>
        <button type="button" className={styles.secondaryButton} onClick={onBackHome}>Volver al inicio</button>
        <a href={contactUrl} target="_blank" rel="noopener noreferrer" className={styles.button}>Contactar por WhatsApp</a>
      </div>
    </section>
  );
}
