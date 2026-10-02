import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { getApiErrorMessage } from "../../api";
import { formatCop } from "../../config/site";
import styles from "./BuyerForm.module.css";

type SubmitHandler = (name: string, phone: string, email: string | undefined, privacyConsent: true) => Promise<void>;

interface Props {
  selectedNumbers: string[];
  totalAmount: number;
  onBack: () => void;
  onSubmit: SubmitHandler;
}

export function BuyerForm({ selectedNumbers, totalAmount, onBack, onSubmit }: Props) {
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [email, setEmail] = useState("");
  const [privacyConsent, setPrivacyConsent] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setSubmitting(true);
    setError("");
    try {
      await onSubmit(name.trim(), phone.trim(), email.trim() || undefined, true);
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
        <div className={styles.actions}>
          <button type="button" className={styles.secondaryButton} onClick={onBack} disabled={submitting}>
            Volver a los números
          </button>
          <button type="submit" className={styles.button} disabled={submitting || selectedNumbers.length === 0 || !privacyConsent}>
            {submitting ? "Reservando…" : "Reservar y continuar"}
          </button>
        </div>
      </form>
    </section>
  );
}
