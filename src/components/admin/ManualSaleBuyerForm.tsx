import type { FormEvent } from "react";
import type { ManualSaleValues } from "../../types/purchase";
import styles from "../../pages/admin/Admin.module.css";

type BuyerValues = Pick<ManualSaleValues, "buyer_name" | "buyer_phone" | "buyer_email" | "payment_method">;

interface Props {
  values: BuyerValues;
  selectedNumbers: string[];
  total: number;
  onChange: (field: keyof BuyerValues, value: string) => void;
  onBack: () => void;
  onSubmit: (event: FormEvent<HTMLFormElement>) => void;
  working: boolean;
}

export function ManualSaleBuyerForm({ values, selectedNumbers, total, onChange, onBack, onSubmit, working }: Props) {
  return (
    <section aria-labelledby="manual-buyer-title">
      <h1 id="manual-buyer-title" className={styles.pageTitle}>Datos de la persona y pago</h1>
      <form className={styles.manualSaleForm} onSubmit={onSubmit}>
        <label>Nombre de la persona
          <input autoComplete="name" required minLength={2} maxLength={120} value={values.buyer_name} onChange={(event) => onChange("buyer_name", event.target.value)} />
        </label>
        <label>Celular
          <input type="tel" autoComplete="tel" inputMode="tel" required minLength={7} maxLength={32} value={values.buyer_phone} onChange={(event) => onChange("buyer_phone", event.target.value)} />
        </label>
        <label>Correo electrónico <span className={styles.optionalLabel}>opcional</span>
          <input type="email" autoComplete="email" maxLength={254} value={values.buyer_email || ""} onChange={(event) => onChange("buyer_email", event.target.value)} />
        </label>

        <fieldset className={styles.paymentMethods}>
          <legend>¿Cómo pagó?</legend>
          <label className={styles.paymentOption}>
            <input type="radio" name="payment-method" value="CASH" checked={values.payment_method === "CASH"} onChange={() => onChange("payment_method", "CASH")} />
            <span><strong>Efectivo</strong><small>Pago recibido en persona</small></span>
          </label>
          <label className={styles.paymentOption}>
            <input type="radio" name="payment-method" value="DAVIPLATA" checked={values.payment_method === "DAVIPLATA"} onChange={() => onChange("payment_method", "DAVIPLATA")} />
            <span><strong>DaviPlata</strong><small>Pago recibido por transferencia</small></span>
          </label>
        </fieldset>

        <aside className={styles.saleSummary} aria-label="Resumen de la venta">
          <strong>{selectedNumbers.length} {selectedNumbers.length === 1 ? "número" : "números"}</strong>
          <span>{[...selectedNumbers].sort().join(", ")}</span>
          <strong>Total: {total.toLocaleString("es-CO")} COP</strong>
        </aside>

        <div className={styles.manualActions}>
          <button type="button" className={styles.secondaryButton} onClick={onBack} disabled={working}>Volver a los números</button>
          <button type="submit" className={styles.approveButton} disabled={working}>{working ? "Registrando venta…" : "Confirmar venta"}</button>
        </div>
      </form>
    </section>
  );
}
