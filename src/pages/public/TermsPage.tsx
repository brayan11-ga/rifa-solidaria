import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, getApiErrorMessage } from "../../api";
import { formatCop, raffleSite } from "../../config/site";
import { prizes } from "../../data/prizes";
import { SkeletonText } from "../../components/skeletons/Skeleton";
import type { Raffle } from "../../types/purchase";
import styles from "./LegalPage.module.css";

export default function TermsPage() {
  const [raffle, setRaffle] = useState<Raffle | null>(null);
  const [loadError, setLoadError] = useState("");

  useEffect(() => {
    let active = true;
    api.get<Raffle>(`/raffles/${raffleSite.id}`)
      .then((response) => { if (active) setRaffle(response.data); })
      .catch((error: unknown) => { if (active) setLoadError(getApiErrorMessage(error, "No se pudo consultar el valor actual por número.")); });
    return () => { active = false; };
  }, []);

  return (
    <main className={styles.container}>
      <p className={styles.eyebrow}>Información para participantes</p>
      <h1 className={styles.title}>Reglas de participación</h1>
      <p className={styles.version}>Información pública de la Rifa Solidaria. Las condiciones que no aparecen definidas se señalan como pendientes, sin completar reglas por inferencia.</p>

      <div className={styles.notice} role="note">
        Estas reglas describen la configuración y el flujo que existen en el proyecto. La organización debe validar su exactitud y completar los puntos pendientes antes de tratar esta página como definitiva. No constituye una garantía de cumplimiento legal.
      </div>

      <section className={styles.section}>
        <h2>Números y valor</h2>
        <p>La rifa tiene 900 números, desde el 100 hasta el 999. {raffle ? <>El valor configurado actualmente es <strong>{formatCop(raffle.price_per_number)}</strong> por número.</> : loadError ? loadError : <span className={styles.loadingInline} role="status" aria-label="Consultando el valor por número" aria-busy="true"><SkeletonText width="100%" /></span>}</p>
      </section>

      <section className={styles.section}>
        <h2>Fecha y mecánica del sorteo</h2>
        <p>El sorteo está programado para el <strong>{raffleSite.drawDate}</strong> y utiliza los resultados de la <strong>{raffleSite.lottery}</strong>. Para el premio mayor se toman las últimas tres cifras del número ganador de cuatro cifras del premio mayor. Después, las últimas tres cifras del primer seco determinan el segundo premio, las del siguiente seco el tercero y las del siguiente seco el cuarto.</p>
        <p>El sistema no calcula ni almacena automáticamente los resultados ganadores.</p>
      </section>

      <section className={styles.section}>
        <h2>Premios publicados</h2>
        <ul className={styles.prizes}>
          {prizes.map((prize) => <li key={prize.place}><strong>{prize.place}:</strong> {prize.name}. {prize.description}</li>)}
        </ul>
      </section>

      <section className={styles.section}>
        <h2>Número ganador no vendido</h2>
        <p>Si el número correspondiente a un premio resulta ganador pero no fue vendido, ese premio no se entrega. No se reasigna automáticamente a otro número y no se realiza un nuevo sorteo automáticamente.</p>
      </section>

      <section className={styles.section}>
        <h2>Selección, reserva y pago</h2>
        <ol>
          <li>La persona selecciona números que aparecen disponibles y proporciona nombre y teléfono; el correo electrónico es opcional.</li>
          <li>Al crear la orden, los números quedan reservados durante 15 minutos, de acuerdo con el tiempo configurado por el servidor.</li>
          <li>El pago indicado es el valor exacto de la reserva. Las instrucciones públicas muestran DaviPlata número {raffleSite.daviplataNumber} y transferencia Bre-B usando ese número como Llave. Antes de confirmar, la persona debe verificar el número/Llave y el nombre del destinatario que muestra su aplicación.</li>
          <li>Dentro del plazo de reserva se debe subir un comprobante legible que corresponda al pago. Se permiten JPEG, PNG, WEBP o PDF de hasta 5 MB.</li>
        </ol>
        <p>Si vence el plazo inicial de 15 minutos antes de enviar el comprobante, la orden expira y los números se liberan. El reloj del servidor determina el vencimiento.</p>
      </section>

      <section className={styles.section}>
        <h2>Revisión del comprobante</h2>
        <p>Subir el comprobante no aprueba el pago automáticamente. La orden queda pendiente de revisión administrativa y los números siguen reservados por un período configurable de 24 horas desde el envío. Si se aprueba el pago, los números quedan asignados a la persona compradora. Si se rechaza o vence el período sin confirmación, los números se liberan. No se promete que la aprobación ocurra antes de una hora concreta.</p>
      </section>

      <section className={styles.section}>
        <h2>Condiciones por confirmar</h2>
        <ul>
          <li>El código no especifica requisitos de edad, residencia u otras condiciones personales de participación.</li>
          <li>El repositorio no documenta permisos o autorizaciones asociados a la operación. Su aplicabilidad debe verificarse según el alcance real de la rifa.</li>
        </ul>
      </section>

      <Link className={styles.backLink} to="/">Volver al inicio</Link>
    </main>
  );
}
