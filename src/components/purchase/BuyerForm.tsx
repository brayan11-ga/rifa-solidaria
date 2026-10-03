import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { getApiErrorMessage } from "../../api";
import { formatCop } from "../../config/site";
import type { PurchaseMode } from "../../types/purchase";
import styles from "./BuyerForm.module.css";

type SubmitHandler = (name: string, phone: string, email: string | undefined, privacyConsent: true, purchaseMode: PurchaseMode) => Promise<void>;

interface Props {
  selectedNumbers: string[];
  totalAmount: number;
  drawDate: string;
  onBack: () => void;
  onSubmit: SubmitHandler;
}

export function BuyerForm({ selectedNumbers, totalAmount, drawDate, onBack, onSubmit }: Props) {
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [email, setEmail] = useState("");
  const [privacyConsent, setPrivacyConsent] = useState(false);
  const [purchaseMode, setPurchaseMode] = useState<PurchaseMode>("PAY_NOW");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setSubmitting(true);
    setError("");
    try {
      await onSubmit(name.trim(), phone.trim(), email.trim() || undefined, true, purchaseMode);
    } catch (submitError: unknown) {
      setError(getApiErrorMessage(submitError, "No fue posible reservar los números. Inténtalo de nuevo."));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <section className={styles.container} aria-labelledby="buyer-form-title">
      <h2 id="buyer-form-title" className={styles.title}>Tus datos</h2>
      <div className={styles.summary}>
        <p>{selectedNumbers.length} número{selectedNumbers.length === 1 ? "" : "s"} seleccionado{selectedNumbers.length === 1 ? "" : "s"}</p>
        <p>Total: {formatCop(totalAmount)}</p>
      </div>
      {error && <p className={styles.error} role="alert">{error}</p>}
      <form onSubmit={handleSubmit} className={styles.form}>
        <div className={styles.inputGroup}>
          <label htmlFor="buyer-name">Nombre completo *</label>
          <input
            id="buyer-name"
            name="name"
            type="text"
            autoComplete="name"
            required
            minLength={2}
            maxLength={120}
            value={name}
            onChange={(event) => setName(event.target.value)}
          />
        </div>
        <div className={styles.inputGroup}>
          <label htmlFor="buyer-phone">Teléfono (WhatsApp) *</label>
          <input
            id="buyer-phone"
            name="tel"
            type="tel"
            autoComplete="tel"
            inputMode="tel"
            required
            minLength={7}
            maxLength={32}
            value={phone}
            onChange={(event) => setPhone(event.target.value)}
          />
        </div>
        <div className={styles.inputGroup}>
          <label htmlFor="buyer-email">Correo electrónico (opcional)</label>
          <input
            id="buyer-email"
            name="email"
            type="email"
            autoComplete="email"
            maxLength={254}
            value={email}
            onChange={(event) => setEmail(event.target.value)}
          />
        </div>
        <label className={styles.consent}>
          <input
            type="checkbox"
            name="privacy-consent"
            required
            checked={privacyConsent}
            onChange={(event) => setPrivacyConsent(event.currentTarget.checked)}
          />
          <span>
            He leído la <Link to="/privacidad" target="_blank" rel="noopener noreferrer">Política de Tratamiento de Datos Personales</Link> y autorizo el tratamiento descrito para gestionar mi reserva, el pago y la revisión del comprobante. Esta casilla no está marcada previamente.
          </span>
        </label>
        <fieldset className={styles.purchaseChoices}>
          <legend>¿Cómo quieres continuar?</legend>
          <label className={styles.purchaseChoice}>
            <input
              type="radio"
              name="purchase-mode"
              value="PAY_NOW"
              checked={purchaseMode === "PAY_NOW"}
              onChange={() => setPurchaseMode("PAY_NOW")}
            />
            <span>
              <strong>Pagar ahora</strong>
              <small>Tendrás 15 minutos para pagar y enviar el comprobante.</small>
            </span>
          </label>
          <label className={styles.purchaseChoice}>
            <input
              type="radio"
              name="purchase-mode"
              value="RESERVE"
              checked={purchaseMode === "RESERVE"}
              onChange={() => setPurchaseMode("RESERVE")}
            />
            <span>
              <strong>Reservar para pagar después</strong>
              <small>Guardaremos tus números hasta el {drawDate}. Reservar no significa participar: el pago debe quedar confirmado antes del sorteo.</small>
            </span>
          </label>
        </fieldset>
        <div className={styles.actions}>
          <button type="button" className={styles.secondaryButton} onClick={onBack} disabled={submitting}>
            Volver a los números
          </button>
          <button type="submit" className={styles.button} disabled={submitting || selectedNumbers.length === 0 || !privacyConsent}>
            {submitting ? "Guardando…" : purchaseMode === "RESERVE" ? "Reservar números" : "Continuar al pago"}
          </button>
        </div>
      </form>
    </section>
  );
}
