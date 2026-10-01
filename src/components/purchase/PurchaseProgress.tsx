import styles from "./PurchaseProgress.module.css";

type Step = 1 | 2 | 3 | 4;

interface Props {
  currentStep: Step;
}

export function PurchaseProgress({ currentStep }: Props) {
  const steps = ["Números", "Datos", "Pago", "Confirmación"];
  return (
    <nav className={styles.progressContainer} aria-label="Progreso de la compra">
      {steps.map((label, index) => {
        const stepNumber = (index + 1) as Step;
        const isActive = stepNumber === currentStep;
        const isCompleted = stepNumber < currentStep;
        return (
          <div
            key={label}
            className={`${styles.step} ${isActive ? styles.active : ""} ${isCompleted ? styles.completed : ""}`}
            aria-current={isActive ? "step" : undefined}
          >
            <span className={styles.circle} aria-hidden="true">{stepNumber}</span>
            <span>{label}</span>
          </div>
        );
      })}
    </nav>
  );
}
