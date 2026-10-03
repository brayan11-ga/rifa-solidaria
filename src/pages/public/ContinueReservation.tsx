import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../../api";
import { normalizePublicTicketCode } from "../../utils/ticketCode";
import styles from "./TicketLookupPage.module.css";

export default function ContinueReservation() {
  const navigate = useNavigate();
  const started = useRef(false);
  const [message, setMessage] = useState("Estamos preparando el acceso seguro a tu reserva…");
  const [error, setError] = useState("");

  useEffect(() => {
    if (started.current) return;
    started.current = true;

    const fragment = decodeURIComponent(window.location.hash.slice(1));
    const separator = fragment.indexOf(".");
    const code = normalizePublicTicketCode(separator >= 0 ? fragment.slice(0, separator) : "");
    const recoveryToken = separator >= 0 ? fragment.slice(separator + 1) : "";
    window.history.replaceState(null, "", `${window.location.pathname}${window.location.search}`);

    if (!code || recoveryToken.length < 40) {
      // oxlint-disable-next-line react/set-state-in-effect -- The URL fragment is an external bearer credential that must be validated before showing the page state.
      setError("El enlace está incompleto o no es válido. Pide a quien creó el apartado que te comparta nuevamente el enlace seguro.");
      return;
    }

    void api.post("/orders/recovery/claim", { code, recovery_token: recoveryToken })
      .then(() => {
        setMessage("Acceso listo. Te llevaremos a tu reserva para continuar.");
        navigate("/comprar", { replace: true });
      })
      .catch((requestError: unknown) => {
        const status = requestError && typeof requestError === "object" && "response" in requestError
          ? (requestError.response as { status?: number } | undefined)?.status
          : undefined;
        setError(status === 410
          ? "Este apartado venció o ya no se puede continuar. Consulta la boleta con su código para revisar el estado."
          : "No se pudo recuperar el apartado. Revisa que el enlace esté completo o pide uno nuevo a quien lo creó.");
      });
  }, [navigate]);

  return (
    <main className={styles.container}>
      <section className={styles.card} aria-labelledby="continue-reservation-title" aria-busy={!error}>
        <h1 id="continue-reservation-title">Continuar con mi apartado</h1>
        {error ? <p className={styles.error} role="alert">{error}</p> : <p role="status">{message}</p>}
      </section>
    </main>
  );
}
