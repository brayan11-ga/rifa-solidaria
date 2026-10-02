import {
  MessageCircle,
  Hash,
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
            Cada número tiene un valor de <strong>{formatCop(raffleSite.pricePerNumberCop)}</strong>.
            Elige tus números disponibles, realiza el pago y envía el comprobante para revisión.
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
              <MessageCircle size={24} />
            </div>

            <span className={styles.number}>01</span>

            <h3>Escríbenos</h3>

            <p>
              Elige tus números disponibles directamente en la página de compra.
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
              <Hash size={24} />
            </div>

            <span className={styles.number}>02</span>

            <h3>Elige tu número</h3>

            <p>
              Escoge uno de los números disponibles entre el 100 y
              el 999.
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
              Paga el valor exacto por DaviPlata o por transferencia Bre-B usando la Llave {raffleSite.daviplataNumber}. Verifica el nombre del destinatario antes de confirmar.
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

            <h3>Confirma tu participación</h3>

            <p>
              Sube el comprobante dentro de los 15 minutos de reserva. Revisaremos el pago.
            </p>
          </motion.article>
        </div>

        <div className={styles.action}>
          <Link to="/comprar" className={styles.button}>
            <MessageCircle size={20} />
            Elegir números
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
