import { formatCop, raffleSite } from "../../config/site";
import { prizes } from "../../data/prizes";
import { Link } from "react-router-dom";
import styles from "./FAQ.module.css";

function FAQ() {
  return (
    <section className={styles.section}>
      <div className={`container ${styles.container}`}>
        <div className={styles.header}>
          <p className={styles.eyebrow}>Preguntas frecuentes</p>

          <h2 className={styles.title}>
            Algunas respuestas antes de participar.
          </h2>
        </div>

        <div className={styles.questions}>
          <details className={styles.item}>
            <summary>¿Cuánto cuesta participar?</summary>

            <p>
              Cada número tiene un valor de {formatCop(raffleSite.pricePerNumberCop)}.
            </p>
          </details>

          <details className={styles.item}>
            <summary>¿Qué números puedo elegir?</summary>

            <p>
              Puedes elegir cualquier número disponible entre el 100 y el 999. En la página de <Link to="/comprar">compra</Link> puedes ver el estado actualizado.
            </p>
          </details>

          <details className={styles.item}>
            <summary>¿Cuándo se realiza el sorteo?</summary>

            <p>
              El sorteo está programado para el {raffleSite.drawDate} y se realizará
              tomando como referencia el resultado de la {raffleSite.lottery}.
            </p>
          </details>

          <details className={styles.item}>
            <summary>
              ¿Cómo se determinan los números ganadores?
            </summary>

            <p>
              Para el premio mayor se toman las últimas tres cifras del número ganador de cuatro cifras del premio mayor de la Lotería de Bogotá. Para los otros premios se toman, en orden, las últimas tres cifras del primer seco, del siguiente seco y del siguiente seco.
            </p>

            <p>Si el número correspondiente a cualquiera de los cuatro premios no fue vendido, ese premio no se entrega, no se reasigna y no se realiza otro sorteo automáticamente.</p>
          </details>

          <details className={styles.item}>
            <summary>¿Cuáles son los premios?</summary>

            <p>
              La rifa cuenta con {prizes.length} premios. El premio principal es
              de {formatCop(raffleSite.mainPrizeCop)}; los demás son los que aparecen
              en la sección de premios.
            </p>
          </details>

          <details className={styles.item}>
            <summary>
              ¿Qué pasa si un número ganador no fue vendido?
            </summary>

            <p>
              Si el número correspondiente a un premio resulta ganador pero no fue vendido, ese premio no se entrega. No se reasigna a otro número ni se realiza un nuevo sorteo.
            </p>
          </details>

          <details className={styles.item}>
            <summary>¿Cómo puedo participar?</summary>

            <p>
              Elige números disponibles en la página de compra, completa tus datos,
              paga el valor exacto por DaviPlata o por transferencia Bre-B usando la Llave {raffleSite.daviplataNumber} y verifica el destinatario antes de confirmar. Sube el comprobante legible en 15 minutos. Después, los números quedan reservados hasta 24 horas mientras se revisa el pago; si se confirma, quedan asignados oficialmente, y si se rechaza o vence sin confirmación, se liberan.
            </p>
          </details>
        </div>
      </div>
    </section>
  );
}

export default FAQ;

