import { Link } from "react-router-dom";
import { raffleSite, whatsappLink } from "../../config/site";
import styles from "./LegalPage.module.css";

export default function PrivacyPage() {
  return (
    <main className={styles.container}>
      <p className={styles.eyebrow}>Información para participantes</p>
      <h1 className={styles.title}>Política de Tratamiento de Datos Personales</h1>
      <p className={styles.version}>Versión {raffleSite.privacyPolicyVersion}. Documento informativo para participantes de la rifa.</p>

      <div className={styles.notice} role="note">
        <strong>Información por definir:</strong> los plazos de conservación, los proveedores tecnológicos concretos y el procedimiento detallado de atención deben ser confirmados por la organización. Este documento es informativo y no garantiza cumplimiento legal.
      </div>

      <section className={styles.section}>
        <h2>Responsable y contacto</h2>
        <p>La responsable de la rifa y del tratamiento de los datos es <strong>Alix Yanith Vera Leal</strong>. El canal de contacto para consultas sobre la rifa y el tratamiento de datos personales es <a className={styles.link} href={whatsappLink("Hola, tengo una consulta sobre la Rifa Solidaria o el tratamiento de mis datos personales.")} target="_blank" rel="noopener noreferrer">WhatsApp 3123785250</a>.</p>
      </section>

      <section className={styles.section}>
        <h2>Datos que utiliza el sistema</h2>
        <ul>
          <li>Nombre completo y teléfono del comprador, solicitados para crear una orden.</li>
          <li>Correo electrónico opcional.</li>
          <li>Números elegidos, monto, estado de la orden y fechas de creación, vencimiento y revisión. Aunque el modelo de orden tiene un campo de método de pago, la compra pública no pregunta cuál opción se utilizó y ese campo queda con su valor predeterminado; no identifica de forma fiable si el pago fue por DaviPlata o Bre-B.</li>
          <li>Comprobante de pago y sus metadatos, como nombre de archivo, formato, tamaño y estado de revisión.</li>
          <li>Para administradores: correo, nombre visible, rol, estado de cuenta, fechas de acceso y registros de auditoría.</li>
          <li>El sistema no define un campo para guardar la dirección IP del comprador. La infraestructura que presta el servicio podría generar registros técnicos; su contenido y retención no están configurados en este repositorio.</li>
        </ul>
      </section>

      <section className={styles.section}>
        <h2>Finalidades descritas por el funcionamiento</h2>
        <ul>
          <li>Gestionar la selección y reserva de números, el monto y el estado de cada orden.</li>
          <li>Recibir el comprobante de pago y permitir que el personal autorizado lo revise y decida aprobarlo o rechazarlo.</li>
          <li>Administrar accesos y registrar acciones realizadas en el panel administrativo.</li>
        </ul>
        <p>El proyecto no muestra envíos automatizados de mensajes promocionales. El teléfono se solicita y queda asociado a la orden, pero no se encontró un proceso automático de contacto al comprador.</p>
      </section>

      <section className={styles.section}>
        <h2>Comprobantes y almacenamiento</h2>
        <p>El archivo lo proporciona el comprador y su contenido concreto no se conoce antes de la carga; puede mostrar datos de la transacción u otra información que aparezca en la imagen o PDF. Se almacena en un directorio privado durante desarrollo y el código prevé almacenamiento compatible con S3 en producción. La base de datos conserva la ubicación del archivo y sus metadatos. La descarga está protegida para el rol SUPER_ADMIN; el comprobante no se publica como archivo abierto.</p>
        <p>La identidad del proveedor concreto de base de datos, alojamiento y almacenamiento de producción no aparece en el código. Debe ser confirmada por la organización antes de cerrar esta política.</p>
      </section>

      <section className={styles.section}>
        <h2>Conservación</h2>
        <p>El código no define plazos ni una tarea automática para borrar órdenes, auditorías o comprobantes. El periodo de conservación debe ser definido por el responsable; esta política no inventa un plazo.</p>
      </section>

      <section className={styles.section}>
        <h2>Cookies y servicios externos</h2>
        <p>La compra usa una cookie HttpOnly para recuperar y autenticar la orden. La cookie se limita a las rutas de órdenes y usa SameSite=Lax y Secure en producción. Si se carga un comprobante, permite consultar el estado de la orden durante el plazo de revisión y una ventana adicional de recuperación de 24 horas. El panel administrativo usa cookies de sesión y protección CSRF.</p>
        <p>El sitio solicita fuentes a Google Fonts. Si el participante abre un enlace de WhatsApp, se conecta voluntariamente con ese servicio; el sitio prepara un mensaje que puede incluir el identificador de la orden y sus números. El proveedor de alojamiento puede generar metadatos técnicos de conexión; su tratamiento concreto no está definido en este repositorio.</p>
      </section>

      <section className={styles.section}>
        <h2>Derechos y solicitudes</h2>
        <p>El titular puede comunicarse por el canal indicado para solicitar información sobre sus datos y, cuando corresponda, su consulta, actualización, rectificación, supresión o revocatoria de autorización. La organización debe definir la verificación de identidad y el procedimiento detallado de atención.</p>
        <p>No se inventa una dirección de contacto. Para información sobre tratamiento de datos personales se puede consultar la <a className={styles.link} href="https://sedeelectronica.sic.gov.co/politica-de-tratamiento-de-datos-personales" target="_blank" rel="noopener noreferrer">Superintendencia de Industria y Comercio</a>.</p>
      </section>

      <section className={styles.section}>
        <h2>Constancia de autorización</h2>
        <p>Antes de crear una reserva, el formulario requiere que la persona marque voluntariamente una casilla, sin preselección. La orden registra la fecha y hora UTC de esa acción y la versión de esta política. La necesidad, alcance y contenido definitivo de la autorización requieren validación jurídica externa; esta página no garantiza cumplimiento legal.</p>
      </section>

      <div className={styles.notice}>
        Esta página describe la información disponible y debe ser revisada por la responsable y, si corresponde, por asesoría jurídica. Siguen pendientes de definición los plazos de conservación, la identidad de los proveedores de producción y el procedimiento detallado de atención.
      </div>
      <Link className={styles.backLink} to="/">Volver al inicio</Link>
    </main>
  );
}
