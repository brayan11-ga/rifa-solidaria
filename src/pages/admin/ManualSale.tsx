import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ManualSaleBuyerForm } from "../../components/admin/ManualSaleBuyerForm";
import { AdminDialog } from "../../components/admin/AdminDialog";
import { ManualSaleNumberSelector } from "../../components/admin/ManualSaleNumberSelector";
import { ManualSaleSelectorSkeleton } from "../../components/skeletons/LoadingSkeletons";
import { api, getApiErrorMessage } from "../../api";
import { raffleSite } from "../../config/site";
import type { AdminOrder, ManualSaleValues, Raffle, RaffleNumber } from "../../types/purchase";
import styles from "./Admin.module.css";

const emptyBuyer = { buyer_name: "", buyer_phone: "", buyer_email: "", payment_method: "CASH" as const };

export default function ManualSale() {
  const navigate = useNavigate();
  const [numbers, setNumbers] = useState<RaffleNumber[]>([]);
  const [raffle, setRaffle] = useState<Raffle | null>(null);
  const [selectedNumbers, setSelectedNumbers] = useState<string[]>([]);
  const [buyer, setBuyer] = useState(emptyBuyer);
  const [step, setStep] = useState<1 | 2>(1);
  const [sale, setSale] = useState<AdminOrder | null>(null);
  const [loading, setLoading] = useState(true);
  const [working, setWorking] = useState(false);
  const [error, setError] = useState("");

  const loadData = useCallback(async () => {
    try {
      const [raffleResponse, numbersResponse] = await Promise.all([
        api.get<Raffle>(`/raffles/${raffleSite.id}`),
        api.get<RaffleNumber[]>(`/raffles/${raffleSite.id}/numbers`),
      ]);
      setRaffle(raffleResponse.data);
      setNumbers(numbersResponse.data);
    } catch (requestError: unknown) {
      setError(getApiErrorMessage(requestError, "No fue posible cargar los números disponibles."));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    // oxlint-disable-next-line react/set-state-in-effect -- loadData syncs this page with the raffle API.
    void loadData();
  }, [loadData]);

  const toggleNumber = (number: string) => {
    setSelectedNumbers((current) => current.includes(number) ? current.filter((item) => item !== number) : [...current, number]);
  };

  const updateBuyer = (field: keyof typeof buyer, value: string) => {
    setBuyer((current) => ({ ...current, [field]: value }));
  };

  const submitSale = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError("");
    setWorking(true);
    try {
      const body: ManualSaleValues = {
        ...buyer,
        buyer_email: buyer.buyer_email.trim() || undefined,
        numbers: selectedNumbers,
      };
      const response = await api.post<AdminOrder>("/admin/sales/manual", body);
      setSale(response.data);
      setNumbers((current) => current.map((item) => selectedNumbers.includes(item.number) ? { ...item, status: "SOLD" } : item));
    } catch (requestError: unknown) {
      setError(getApiErrorMessage(requestError, "No fue posible registrar la venta. Comprueba que los números sigan disponibles."));
      if (requestError && typeof requestError === "object" && "response" in requestError) {
        await loadData();
      }
    } finally {
      setWorking(false);
    }
  };

  const startNextSale = async () => {
    setSale(null);
    setSelectedNumbers([]);
    setBuyer(emptyBuyer);
    setStep(1);
    setLoading(true);
    setError("");
    await loadData();
  };

  if (loading) return <AdminDialog open title="Registrar venta manual" closeDisabled={working} onClose={() => navigate("/admin/sales")}><ManualSaleSelectorSkeleton /></AdminDialog>;
  if (!raffle) return <AdminDialog open title="Registrar venta manual" onClose={() => navigate("/admin/sales")}><section><h1 className={styles.pageTitle}>Venta manual</h1><p className={styles.error} role="alert">{error || "No se encontró la rifa."}</p><button className={styles.secondaryButton} onClick={() => { setLoading(true); void loadData(); }}>Intentar de nuevo</button></section></AdminDialog>;

  if (sale) {
    return (
      <AdminDialog open title="Venta registrada" onClose={() => navigate("/admin/sales")}>
      <section aria-labelledby="sale-complete-title" className={styles.detailCard}>
        <p className={styles.successKicker}>Venta registrada</p>
        <h1 id="sale-complete-title" className={styles.pageTitle}>¡Listo! La venta quedó guardada.</h1>
        <p>Los números ya aparecen como vendidos y no se pueden volver a elegir.</p>
        <dl className={styles.saleConfirmation}>
          <div><dt>Comprador</dt><dd>{sale.buyer_name}</dd></div>
          <div><dt>Números</dt><dd>{sale.items.map((item) => item.number).join(", ")}</dd></div>
          <div><dt>Pago recibido</dt><dd>{sale.payment_method === "CASH" ? "Efectivo" : "DaviPlata"}</dd></div>
          <div><dt>Total</dt><dd>{sale.total_amount.toLocaleString("es-CO")} COP</dd></div>
        </dl>
        <div className={styles.manualActions}>
          <button className={styles.approveButton} type="button" onClick={() => void startNextSale()}>Registrar otra venta</button>
          <Link className={styles.secondaryButton} to="/admin/sales">Ver mis ventas</Link>
        </div>
      </section>
      </AdminDialog>
    );
  }

  return (
    <AdminDialog open title="Registrar venta manual" closeDisabled={working} onClose={() => navigate("/admin/sales")}>
    <section aria-busy={working}>
      <p className={styles.stepLabel}>Paso {step} de 2</p>
      {error && <p className={styles.error} role="alert">{error}</p>}
      {step === 1 ? (
        <>
          <ManualSaleNumberSelector numbers={numbers} selectedNumbers={selectedNumbers} onSelect={toggleNumber} />
          <div className={styles.manualActions}>
            <button className={styles.approveButton} type="button" disabled={!selectedNumbers.length} onClick={() => setStep(2)}>
              Continuar con el comprador{selectedNumbers.length > 0 ? ` · ${selectedNumbers.length}` : ""}
            </button>
          </div>
        </>
      ) : (
        <ManualSaleBuyerForm
          values={buyer}
          selectedNumbers={selectedNumbers}
          total={selectedNumbers.length * raffle.price_per_number}
          onChange={updateBuyer}
          onBack={() => setStep(1)}
          onSubmit={(event) => void submitSale(event)}
          working={working}
        />
      )}
    </section>
    </AdminDialog>
  );
}
