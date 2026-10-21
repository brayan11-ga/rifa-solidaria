import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate, useOutletContext } from "react-router-dom";
import { api, getApiErrorMessage } from "../../api";
import { raffleSite } from "../../config/site";
import { AdminDialog } from "../../components/admin/AdminDialog";
import { ManualSaleNumberSelector } from "../../components/admin/ManualSaleNumberSelector";
import { ManualSaleSelectorSkeleton } from "../../components/skeletons/LoadingSkeletons";
import type { AdminReservationCreated, AdminUser, Raffle, RaffleNumber } from "../../types/purchase";
import styles from "./Admin.module.css";

type FormState = { buyer_name: string; buyer_phone: string; buyer_email: string };

function formatDeadline(value: string | null): string {
  if (!value) return `${raffleSite.drawDate}, hora de Colombia`;
  return new Intl.DateTimeFormat("es-CO", {
    dateStyle: "long",
    timeStyle: "short",
    timeZone: "America/Bogota",
  }).format(new Date(value));
}

export default function AdminReservation() {
  const user = useOutletContext<AdminUser>();
  const navigate = useNavigate();
  const [numbers, setNumbers] = useState<RaffleNumber[]>([]);
  const [raffle, setRaffle] = useState<Raffle | null>(null);
  const [selectedNumbers, setSelectedNumbers] = useState<string[]>([]);
  const [buyer, setBuyer] = useState<FormState>({ buyer_name: "", buyer_phone: "", buyer_email: "" });
  const [privacyConsent, setPrivacyConsent] = useState(false);
  const [step, setStep] = useState<1 | 2>(1);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [created, setCreated] = useState<AdminReservationCreated | null>(null);
  const [resumeLink, setResumeLink] = useState("");
  const [copied, setCopied] = useState(false);
  const [loading, setLoading] = useState(true);
  const [working, setWorking] = useState(false);
  const [error, setError] = useState("");

  const loadData = useCallback(async () => {
    try {
      const [raffleResponse, numbersResponse] = await Promise.all([
        api.get<Raffle>(`/raffles/${raffleSite.id}`),
        api.get<RaffleNumber[]>(`/raffles/${raffleSite.id}/numbers`),
      ]);
      setRaffle(raffleResponse.data);
      setNumbers(numbersResponse.data);
    } catch (requestError: unknown) {
      setError(getApiErrorMessage(requestError, "No fue posible cargar los números disponibles."));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    // oxlint-disable-next-line react/set-state-in-effect -- Load this form from the current raffle state.
    void loadData();
  }, [loadData]);

  const toggleNumber = (number: string) => {
    setSelectedNumbers((current) => current.includes(number)
      ? current.filter((item) => item !== number)
      : current.length < 5 ? [...current, number] : current);
  };

  const createReservation = async () => {
    if (!raffle || !privacyConsent || selectedNumbers.length < 1 || selectedNumbers.length > 5) return;
    setWorking(true);
    setError("");
    try {
      const response = await api.post<AdminReservationCreated>("/admin/orders/reservations", {
        ...buyer,
        buyer_email: buyer.buyer_email.trim() || null,
        numbers: selectedNumbers,
        privacy_consent: true,
      });
      const link = new URL("/continuar-reserva", window.location.origin);
      link.hash = `${response.data.order.public_code}.${response.data.recovery_token}`;
      setCreated(response.data);
      setResumeLink(link.toString());
      setConfirmOpen(false);
    } catch (requestError: unknown) {
      setError(getApiErrorMessage(requestError, "No se pudo crear el apartado. Comprueba que todos los números sigan disponibles."));
      await loadData();
      setConfirmOpen(false);
    } finally {
      setWorking(false);
    }
  };

  const copyResumeLink = async () => {
    try {
      await navigator.clipboard.writeText(resumeLink);
      setCopied(true);
    } catch {
      setError("No se pudo copiar el enlace. Selecciónalo y cópialo manualmente.");
    }
  };

  if (loading) return <AdminDialog open title="Crear apartado" closeDisabled={working} onClose={() => navigate("/admin/sales")}><ManualSaleSelectorSkeleton /></AdminDialog>;
  if (!raffle) return <AdminDialog open title="Crear apartado" onClose={() => navigate("/admin/sales")}><section><h1 className={styles.pageTitle}>Crear apartado</h1><p className={styles.error} role="alert">{error || "No se encontró la rifa."}</p></section></AdminDialog>;

  if (created) {
    const order = created.order;
    return (
      <AdminDialog open title="Apartado creado" onClose={() => navigate("/admin/sales")}>
      <section className={styles.detailCard} aria-labelledby="admin-reservation-created">
        <p className={styles.successKicker}>APARTADO · PAGO PENDIENTE</p>
        <h1 id="admin-reservation-created" className={styles.pageTitle}>Apartado creado</h1>
        <dl className={styles.saleConfirmation}>
          <div><dt>Boleta</dt><dd>{order.public_code}</dd></div>
          <div><dt>Persona</dt><dd>{order.buyer_name}</dd></div>
          <div><dt>Números apartados</dt><dd>{order.items.map((item) => item.number).join(" · ")}</dd></div>
          <div><dt>Total por pagar</dt><dd>{order.total_amount.toLocaleString("es-CO")} COP</dd></div>
          <div><dt>Vencimiento</dt><dd>{formatDeadline(order.expires_at)}</dd></div>
          <div><dt>Estado</dt><dd>Apartado; todavía no participa en el sorteo.</dd></div>
        </dl>
        <p>Comparte este enlace únicamente con la persona. Le permitirá continuar desde su navegador y enviar el comprobante. El código de boleta por sí solo no autoriza a subir archivos.</p>
        <label className={styles.shareLinkLabel} htmlFor="reservation-resume-link">Enlace seguro para continuar</label>
        <input id="reservation-resume-link" className={styles.shareLinkInput} value={resumeLink} readOnly onFocus={(event) => event.currentTarget.select()} />
        <div className={styles.manualActions}>
          <button type="button" className={styles.primaryButton} onClick={() => void copyResumeLink()}>{copied ? "Enlace copiado" : "Copiar enlace para la persona"}</button>
          {user.role === "SUPER_ADMIN" ? (
            <Link className={styles.secondaryButton} to={`/admin/orders/${order.id}`}>Ver orden</Link>
          ) : (
            <Link className={styles.secondaryButton} to="/admin/sales">Ver mis registros</Link>
          )}
        </div>
      </section>
      </AdminDialog>
    );
  }

  return (
    <AdminDialog open title="Crear apartado" closeDisabled={working} onClose={() => navigate("/admin/sales")}>
    <section aria-busy={working}>
      <h1 className={styles.pageTitle}>Crear apartado</h1>
      <p className={styles.helperText}>Apartar no significa vender ni participar. La persona debe pagar y tener el pago confirmado antes del sorteo.</p>
      {error && <p className={styles.error} role="alert">{error}</p>}
      {confirmOpen ? (
        <section className={styles.reservationReview} aria-labelledby="reservation-confirm-title">
          <h2 id="reservation-confirm-title">¿Crear este apartado?</h2>
          <p><strong>Persona:</strong> {buyer.buyer_name}</p>
          <p><strong>Teléfono:</strong> {buyer.buyer_phone}</p>
          {buyer.buyer_email.trim() && <p><strong>Correo:</strong> {buyer.buyer_email}</p>}
          <p><strong>Números:</strong> {[...selectedNumbers].sort().join(" · ")}</p>
          <p><strong>Total:</strong> {(selectedNumbers.length * raffle.price_per_number).toLocaleString("es-CO")} COP</p>
          <p><strong>Vencimiento:</strong> al cierre del {raffleSite.drawDate}, hora de Colombia.</p>
          <p>Quedará como <strong>APARTADO — PAGO PENDIENTE</strong>. No se marcará como vendido.</p>
          <div className={styles.manualActions}>
            <button type="button" className={styles.secondaryButton} onClick={() => setConfirmOpen(false)} disabled={working}>Volver al formulario</button>
            <button type="button" className={styles.approveButton} onClick={() => void createReservation()} disabled={working}>{working ? "Creando apartado…" : "Crear apartado"}</button>
          </div>
        </section>
      ) : step === 1 ? (
        <>
          <ManualSaleNumberSelector numbers={numbers} selectedNumbers={selectedNumbers} onSelect={toggleNumber} maxNumbers={5} purpose="reservation" />
          <div className={styles.manualActions}>
            <button type="button" className={styles.primaryButton} disabled={!selectedNumbers.length} onClick={() => setStep(2)}>Continuar con los datos</button>
          </div>
        </>
      ) : (
        <form className={styles.adminCreateForm} onSubmit={(event: FormEvent<HTMLFormElement>) => { event.preventDefault(); setConfirmOpen(true); }}>
          <h2>Datos de la persona</h2>
          <label>Nombre completo
            <input required minLength={2} maxLength={120} autoComplete="name" value={buyer.buyer_name} onChange={(event) => setBuyer((current) => ({ ...current, buyer_name: event.target.value }))} />
          </label>
          <label>Teléfono
            <input required type="tel" inputMode="tel" autoComplete="tel" minLength={7} maxLength={32} value={buyer.buyer_phone} onChange={(event) => setBuyer((current) => ({ ...current, buyer_phone: event.target.value }))} />
          </label>
          <label>Correo electrónico <small>Opcional</small>
            <input type="email" maxLength={254} autoComplete="email" value={buyer.buyer_email} onChange={(event) => setBuyer((current) => ({ ...current, buyer_email: event.target.value }))} />
          </label>
          <div className={styles.reservationConsent}>
            <label htmlFor="admin-reservation-privacy-consent">
              <input id="admin-reservation-privacy-consent" type="checkbox" required checked={privacyConsent} onChange={(event) => setPrivacyConsent(event.currentTarget.checked)} />
              <span>Confirmo que la persona autorizó el tratamiento de sus datos.</span>
            </label>
            <Link to="/privacidad" target="_blank" rel="noopener noreferrer">Leer Política de Privacidad</Link>
          </div>
          <aside className={styles.saleSummary}>
            <strong>{selectedNumbers.length} números: {[...selectedNumbers].sort().join(" · ")}</strong>
            <strong>Total por pagar: {(selectedNumbers.length * raffle.price_per_number).toLocaleString("es-CO")} COP</strong>
            <span>Vence al cierre del {raffleSite.drawDate}, hora de Colombia.</span>
          </aside>
          <div className={styles.manualActions}>
            <button type="button" className={styles.secondaryButton} onClick={() => setStep(1)} disabled={working}>Volver a números</button>
            <button type="submit" className={styles.approveButton} disabled={working || !privacyConsent}>Revisar apartado</button>
          </div>
        </form>
      )}
    </section>
    </AdminDialog>
  );
}
