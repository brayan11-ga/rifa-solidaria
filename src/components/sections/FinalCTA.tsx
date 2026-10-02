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
            Si quieres participar en la rifa o conocer los números
            disponibles, escríbenos directamente por WhatsApp.
          </p>

          <div className={styles.actions}>
            <Link to="/comprar" className={styles.button}>
              Elegir número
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
