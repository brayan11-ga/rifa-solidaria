import {
  Hash,
  CalendarClock,
  CreditCard,
  Check,
} from "lucide-react";
import { motion, useReducedMotion } from "motion/react";
import { Link } from "react-router-dom";
import { formatCop, raffleSite, whatsappLink } from "../../config/site";
import styles from "./HowToParticipate.module.css";

const whatsappUrl = whatsappLink("Hola, quiero participar en la Rifa Solidaria y tengo una consulta.");

function HowToParticipate() {
  const shouldReduceMotion = useReducedMotion();

  return (
    <section id="participar" className={styles.section}>
      <div className={`container ${styles.container}`}>
        <div className={styles.header}>
          <p className={styles.eyebrow}>Cómo participar</p>

          <h2 className={styles.title}>
            Participar es muy sencillo.
          </h2>

          <p className={styles.description}>
            Cada número cuesta <strong>{formatCop(raffleSite.pricePerNumberCop)}</strong>. Elige hasta cinco. Puedes pagar ahora o reservar para pagar después.
          </p>
        </div>

        <div className={styles.steps}>
          <motion.article
            className={styles.step}
            initial={{
              opacity: 0,
              y: shouldReduceMotion ? 0 : 25,
            }}
            whileInView={{
              opacity: 1,
              y: 0,
            }}
            viewport={{ once: true, amount: 0.2 }}
            transition={{
              duration: shouldReduceMotion ? 0 : 0.5,
              ease: "easeOut",
            }}
          >
            <div className={styles.icon}>
              <Hash size={24} />
            </div>

            <span className={styles.number}>01</span>

            <h3>Elige tus números</h3>

            <p>
              Selecciona hasta cinco números que estén disponibles.
            </p>
          </motion.article>

          <motion.article
            className={styles.step}
            initial={{
              opacity: 0,
              y: shouldReduceMotion ? 0 : 25,
            }}
            whileInView={{
              opacity: 1,
              y: 0,
            }}
            viewport={{ once: true, amount: 0.2 }}
            transition={{
              duration: shouldReduceMotion ? 0 : 0.5,
              delay: shouldReduceMotion ? 0 : 0.1,
              ease: "easeOut",
            }}
          >
            <div className={styles.icon}>
              <CalendarClock size={24} />
            </div>

            <span className={styles.number}>02</span>

            <h3>Paga ahora o reserva</h3>

            <p>
              Puedes pagar y enviar el comprobante en 15 minutos, o reservar y pagar antes del {raffleSite.drawDate}.
            </p>
          </motion.article>

          <motion.article
            className={styles.step}
            initial={{
              opacity: 0,
              y: shouldReduceMotion ? 0 : 25,
            }}
            whileInView={{
              opacity: 1,
              y: 0,
            }}
            viewport={{ once: true, amount: 0.2 }}
            transition={{
              duration: shouldReduceMotion ? 0 : 0.5,
              delay: shouldReduceMotion ? 0 : 0.2,
              ease: "easeOut",
            }}
          >
            <div className={styles.icon}>
              <CreditCard size={24} />
            </div>

            <span className={styles.number}>03</span>

            <h3>Realiza el pago</h3>

            <p>
              Si eliges pagar ahora, usa DaviPlata o Bre-B y guarda el comprobante. Si reservaste, realiza el pago antes del {raffleSite.drawDate}.
            </p>
          </motion.article>

          <motion.article
            className={styles.step}
            initial={{
              opacity: 0,
              y: shouldReduceMotion ? 0 : 25,
            }}
            whileInView={{
              opacity: 1,
              y: 0,
            }}
            viewport={{ once: true, amount: 0.2 }}
            transition={{
              duration: shouldReduceMotion ? 0 : 0.5,
              delay: shouldReduceMotion ? 0 : 0.3,
              ease: "easeOut",
            }}
          >
            <div className={styles.icon}>
              <Check size={24} />
            </div>

            <span className={styles.number}>04</span>

            <h3>Espera la confirmación</h3>

            <p>
              Reservar no significa participar. Solo los números pagados y confirmados participan en el sorteo.
            </p>
          </motion.article>
        </div>

        <div className={styles.action}>
          <Link to="/numeros-disponibles" className={styles.button}>
            <Hash size={20} />
            VER NÚMEROS DISPONIBLES
          </Link>

          <p>
            <a href={whatsappUrl} target="_blank" rel="noopener noreferrer">¿Tienes dudas? Escríbenos por WhatsApp.</a>
          </p>
        </div>
      </div>
    </section>
  );
}

export default HowToParticipate;
