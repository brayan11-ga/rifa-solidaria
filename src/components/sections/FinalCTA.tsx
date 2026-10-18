import { MessageCircle } from "lucide-react";
import { Link } from "react-router-dom";
import { whatsappLink } from "../../config/site";
import styles from "./FinalCTA.module.css";
const whatsappUrl = whatsappLink("Hola, quiero participar en la Rifa Solidaria y conocer los números disponibles.");

function FinalCTA() {
  return (
    <section className={styles.section}>
      <div className={`container ${styles.container}`}>
        <div className={styles.content}>
          <p className={styles.eyebrow}>
            Tus manos, su avance
          </p>

          <h2 className={styles.title}>
            Una participación puede ayudar a Gabriel a seguir avanzando.
          </h2>

          <p className={styles.description}>
            Revisa los números disponibles y elige hasta cinco para tu participación.
          </p>

          <div className={styles.actions}>
            <Link to="/numeros-disponibles" className={styles.button}>
              VER NÚMEROS DISPONIBLES
            </Link>
            <a href={whatsappUrl} className={styles.button} target="_blank" rel="noopener noreferrer">
              <MessageCircle size={20} />
              Contactar por WhatsApp
            </a>
          </div>
        </div>
      </div>
    </section>
  );
}

export default FinalCTA;
