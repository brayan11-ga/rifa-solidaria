import { useEffect, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { api, getApiErrorMessage } from "../../api";
import { formatCop, raffleSite, whatsappLink } from "../../config/site";
import type { PublicTicketSnapshot } from "../../types/purchase";
import { startOrderStatusPolling } from "../../utils/orderStatusPolling";
import { normalizePublicTicketCode } from "../../utils/ticketCode";
import { orderStatusLabel } from "../../utils/orderStatus";
import { Skeleton, SkeletonButton, SkeletonText } from "../../components/skeletons/Skeleton";
import styles from "./TicketLookupPage.module.css";

function TicketResultSkeleton() {
  return (
    <div role="status" aria-label="Consultando el estado de tu boleta" aria-busy="true">
      <article className={styles.ticket} aria-hidden="true">
        <header>
          <SkeletonText width="7rem" className={styles.eyebrow} />
          <SkeletonText width="min(75%, 20rem)" height="1.8rem" className={styles.resultTitle} />
          <SkeletonText width="min(90%, 24rem)" height="2.5rem" className={styles.code} />
          <Skeleton width="min(70%, 18rem)" height="2.5rem" className={styles.status} />
        </header>
        <dl>
          {Array.from({ length: 6 }, (_, index) => (
            <div key={index}>
              <SkeletonText width="6rem" height="0.75rem" />
              <SkeletonText width={index % 2 === 0 ? "70%" : "85%"} className={styles.ticketValueSkeleton} />
            </div>
          ))}
        </dl>
        <div className={styles.ticketMessageSkeleton}>
          <SkeletonText width="100%" />
          <SkeletonText width="82%" />
        </div>
        <SkeletonButton width="100%" className={styles.ticketActionSkeleton} />
        <SkeletonButton width="100%" className={styles.ticketActionSkeleton} />
      </article>
    </div>
  );
}

function formatLocalDate(value: string): string {
  const date = new Date(value);
  if (!Number.isFinite(date.getTime())) return "No disponible";
  return new Intl.DateTimeFormat("es-CO", {
    dateStyle: "long",
    timeStyle: "short",
    timeZone: "America/Bogota",
  }).format(date);
}

export default function TicketLookupPage() {
  const [code, setCode] = useState("");
  const [ticket, setTicket] = useState<PublicTicketSnapshot | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [statusError, setStatusError] = useState("");

  useEffect(() => {
    if (!ticket || !["PENDING_PAYMENT", "RESERVATION", "PENDING_REVIEW"].includes(ticket.status)) return;
    let active = true;
    const controller = new AbortController();
    const refreshStatus = async () => {
      try {
        const response = await api.post<PublicTicketSnapshot>(
          "/orders/lookup",
          { code: ticket.code },
          { signal: controller.signal },
        );
        if (!active) return;
        setStatusError("");
        if (response.data.status !== ticket.status) setTicket(response.data);
      } catch {
        if (active && !controller.signal.aborted) {
          setStatusError("No pudimos actualizar el estado ahora. Se muestra el último estado confirmado por el servidor.");
        }
      }
    };
    const stopPolling = startOrderStatusPolling(refreshStatus);
    return () => {
      active = false;
      controller.abort();
      stopPolling();
    };
  }, [ticket]);

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError("");
    setStatusError("");
    setTicket(null);
    const normalizedCode = normalizePublicTicketCode(code);
    if (!normalizedCode) {
      setError("Revisa el formato del código. Debe comenzar con RS- y tener 16 letras o números.");
      return;
    }
    setLoading(true);
    try {
      const response = await api.post<PublicTicketSnapshot>("/orders/lookup", { code: normalizedCode });
      setTicket(response.data);
    } catch (requestError: unknown) {
      setError(getApiErrorMessage(requestError, "No encontramos una boleta con ese código. Revisa que esté escrito correctamente e inténtalo de nuevo."));
    } finally {
      setLoading(false);
    }
  };

  return (
    <main className={styles.container}>
      <section className={styles.card} aria-labelledby="ticket-lookup-title">
        <p className={styles.eyebrow}>Rifa Solidaria</p>
        <h1 id="ticket-lookup-title">Consultar mi boleta</h1>
        <p className={styles.intro}>¿Ya compraste tus números? Escribe el código que aparece en tu boleta para consultar el estado de tu compra.</p>
        <form className={styles.form} onSubmit={(event) => void submit(event)}>
          <label>
            Código de boleta
            <input
              autoComplete="off"
              autoCapitalize="characters"
              maxLength={24}
              placeholder="RS-K7M4P9Q2X6W8D3H5"
              required
              spellCheck={false}
              value={code}
              onChange={(event) => setCode(event.target.value)}
            />
          </label>
          <p className={styles.hint}>Tu código tiene un formato similar a <strong>RS-K7M4P9Q2X6W8D3H5</strong>.</p>
          {error && <p className={styles.error} role="alert">{error}</p>}
          <button type="submit" disabled={loading}>{loading ? "Consultando…" : "Consultar boleta"}</button>
        </form>
      </section>

      {ticket && (
        <article className={styles.ticket} aria-live="polite">
          {statusError && <p className={styles.error} role="status">{statusError}</p>}
          <header>
            <p className={styles.eyebrow}>Rifa Solidaria</p>
            <h2 className={styles.resultTitle}>Boleta de participación</h2>
            <strong className={styles.code}>{ticket.code}</strong>
            <p className={styles.status}>{orderStatusLabel[ticket.status]}</p>
          </header>
          <dl>
            <div><dt>Números</dt><dd>{ticket.items.map((item) => item.number).join(" · ")}</dd></div>
            <div><dt>Cantidad</dt><dd>{ticket.items.length} {ticket.items.length === 1 ? "número" : "números"}</dd></div>
            <div><dt>Valor total</dt><dd>{formatCop(ticket.total_amount)}</dd></div>
            <div><dt>Fecha de compra</dt><dd>{formatLocalDate(ticket.created_at)}</dd></div>
            <div><dt>Fecha del sorteo</dt><dd>{raffleSite.drawDate}</dd></div>
            <div><dt>Resultado de referencia</dt><dd>{raffleSite.lottery}</dd></div>
            {ticket.expires_at && (ticket.status === "RESERVATION" || ticket.status === "PENDING_PAYMENT") && (
              <div><dt>Fecha límite para pagar</dt><dd>{formatLocalDate(ticket.expires_at)}</dd></div>
            )}
          </dl>
          {ticket.status === "APPROVED" && <p className={styles.message}>Pago confirmado. Estos números están asignados oficialmente a la persona compradora.</p>}
          {ticket.status === "PENDING_REVIEW" && <p className={styles.message}>Recibimos tu comprobante. Tus números siguen reservados mientras verificamos el pago, pero todavía no participas en el sorteo. Cuando confirmemos el pago, quedarán oficialmente asignados a tu nombre.</p>}
          {ticket.status === "RESERVATION" && <p className={styles.message}>Tus números están reservados hasta el {formatLocalDate(ticket.expires_at || "")}. Reservar no significa participar. Continúa con el pago desde el navegador donde hiciste la reserva; cuando confirmemos el pago, tus números participarán en el sorteo.</p>}
          {ticket.status === "REJECTED" && <p className={styles.message}>El pago no pudo confirmarse y estos números fueron liberados. Si ya realizaste el pago o tienes alguna duda, puedes comunicarte con nosotros por WhatsApp.</p>}
          {ticket.status === "EXPIRED" && <p className={styles.message}>La reserva venció y los números fueron liberados.</p>}
          {ticket.status === "PENDING_PAYMENT" && <p className={styles.message}>Tus números están apartados por un tiempo corto, pero todavía no participas. Continúa desde el navegador donde comenzaste para realizar el pago.</p>}
          <button type="button" className={styles.printButton} onClick={() => window.print()}>Guardar / imprimir boleta</button>
          <Link to="/numeros-disponibles" className={styles.buyLink}>Consultar números disponibles</Link>
          {ticket.status === "PENDING_PAYMENT" && <Link to="/comprar" className={styles.buyLink}>Continuar con el pago</Link>}
          {ticket.status === "RESERVATION" && <Link to="/comprar" className={styles.buyLink}>Continuar con mi reserva</Link>}
          {ticket.status === "REJECTED" && <a href={whatsappLink(`Hola, tengo una consulta sobre la boleta ${ticket.code} de la Rifa Solidaria.`)} target="_blank" rel="noopener noreferrer" className={styles.buyLink}>Contactar por WhatsApp</a>}
          {!["PENDING_PAYMENT", "RESERVATION"].includes(ticket.status) && <Link to="/comprar" state={{ startNewPurchase: true }} className={styles.buyLink}>Elegir nuevos números</Link>}
        </article>
      )}
      {loading && <TicketResultSkeleton />}
    </main>
  );
}
