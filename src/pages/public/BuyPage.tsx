import { useCallback, useEffect, useState } from "react";
import axios from "axios";
import { useNavigate } from "react-router-dom";
import { api, getApiErrorMessage } from "../../api";
import { raffleSite } from "../../config/site";
import type { Order, Raffle, RaffleNumber } from "../../types/purchase";
import { BuyerForm } from "../../components/purchase/BuyerForm";
import { NumberSelector } from "../../components/purchase/NumberSelector";
import { PaymentInstructions } from "../../components/purchase/PaymentInstructions";
import { PurchaseProgress } from "../../components/purchase/PurchaseProgress";
import { PurchaseSuccess } from "../../components/purchase/PurchaseSuccess";
import { ReceiptUpload } from "../../components/purchase/ReceiptUpload";
import styles from "./BuyPage.module.css";

type Step = 1 | 2 | 3 | 4;
const PURCHASE_STORAGE_KEY = "rifa_solidaria_pending_purchase";

interface RestoredPurchase {
  order: Order;
  step: 3 | 4;
}

function restorePurchase(): RestoredPurchase | null {
  try {
    const raw = sessionStorage.getItem(PURCHASE_STORAGE_KEY);
    if (!raw) return null;
    const value: unknown = JSON.parse(raw);
    if (typeof value !== "object" || value === null || !("order" in value)) return null;
    const order = value.order as Order;
    if (!Number.isInteger(order.id) || !Array.isArray(order.items)) return null;
    if (order.status === "PENDING_PAYMENT" && order.upload_token && order.expires_at && Date.parse(order.expires_at) > Date.now()) {
      return { order, step: 3 };
    }
    if (order.status === "PENDING_REVIEW" && order.receipt) return { order, step: 4 };
  } catch {
    // Ignore damaged session state and let the buyer start a fresh purchase.
  }
  sessionStorage.removeItem(PURCHASE_STORAGE_KEY);
  return null;
}

export default function BuyPage() {
  const navigate = useNavigate();
  const [restoredPurchase] = useState(restorePurchase);
  const [numbers, setNumbers] = useState<RaffleNumber[]>([]);
  const [selectedNumbers, setSelectedNumbers] = useState<string[]>([]);
  const [raffle, setRaffle] = useState<Raffle | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [step, setStep] = useState<Step>(restoredPurchase?.step ?? 1);
  const [order, setOrder] = useState<Order | null>(restoredPurchase?.order ?? null);
  const [errorMessage, setErrorMessage] = useState("");

  const refreshNumbers = useCallback(async () => {
    const response = await api.get<RaffleNumber[]>(`/raffles/${raffleSite.id}/numbers`);
    setNumbers(response.data);
    setSelectedNumbers((current) =>
      current.filter((number) => response.data.some((item) => item.number === number && item.status === "AVAILABLE")),
    );
    return response.data;
  }, []);

  const loadPurchaseData = useCallback(async () => {
    try {
      const [raffleResponse, numbersResponse] = await Promise.all([
        api.get<Raffle>(`/raffles/${raffleSite.id}`),
        api.get<RaffleNumber[]>(`/raffles/${raffleSite.id}/numbers`),
      ]);
      setRaffle(raffleResponse.data);
      setNumbers(numbersResponse.data);
      setSelectedNumbers((current) =>
        current.filter((number) => numbersResponse.data.some((item) => item.number === number && item.status === "AVAILABLE")),
      );
    } catch (error: unknown) {
      setLoadError(getApiErrorMessage(error, "No fue posible cargar los números."));
    } finally {
      setLoading(false);
    }
  }, []);

  const retryPurchaseData = () => {
    setLoading(true);
    setLoadError("");
    void loadPurchaseData();
  };

  useEffect(() => {
    // oxlint-disable-next-line react/set-state-in-effect -- loadPurchaseData synchronizes this route with its API response.
    void loadPurchaseData();
  }, [loadPurchaseData]);

  useEffect(() => {
    if (!order) {
      sessionStorage.removeItem(PURCHASE_STORAGE_KEY);
      return;
    }
    sessionStorage.setItem(PURCHASE_STORAGE_KEY, JSON.stringify({ order, step }));
  }, [order, step]);

  useEffect(() => {
    if (step !== 1) return;
    const refreshIfVisible = () => {
      if (document.visibilityState === "visible") void refreshNumbers().catch(() => undefined);
    };
    const interval = window.setInterval(refreshIfVisible, 30_000);
    window.addEventListener("focus", refreshIfVisible);
    return () => {
      window.clearInterval(interval);
      window.removeEventListener("focus", refreshIfVisible);
    };
  }, [refreshNumbers, step]);

  const handleCreateOrder = async (name: string, phone: string, email?: string) => {
    setErrorMessage("");
    try {
      const response = await api.post<Order>("/orders", {
        buyer_name: name,
        buyer_phone: phone,
        buyer_email: email || null,
        numbers: selectedNumbers,
      });
      setOrder(response.data);
      setStep(3);
    } catch (error: unknown) {
      setErrorMessage(getApiErrorMessage(error, "No fue posible reservar estos números."));
      if (axios.isAxiosError(error) && error.response?.status === 409) {
        try {
          await refreshNumbers();
        } catch {
          setErrorMessage("Algunos números ya no están disponibles y no se pudo actualizar la lista. Inténtalo de nuevo.");
        }
        setStep(1);
      }
    }
  };

  const handleReceiptSuccess = (updatedOrder: Order) => {
    setOrder(updatedOrder);
    setStep(4);
  };

  const resetPurchase = () => {
    setOrder(null);
    setSelectedNumbers([]);
    setErrorMessage("");
    setStep(1);
    void refreshNumbers().catch(() => undefined);
    navigate("/");
  };

  if (loading) return <div className={styles.container} role="status">Cargando números…</div>;
  if (loadError || !raffle) {
    return (
      <main className={styles.container}>
        <p className={styles.error} role="alert">{loadError || "No se encontró la rifa."}</p>
        <button className={styles.retryButton} type="button" onClick={retryPurchaseData}>
          Intentar de nuevo
        </button>
      </main>
    );
  }

  return (
    <main className={styles.container}>
      <PurchaseProgress currentStep={step} />
      {errorMessage && <p className={styles.error} role="alert">{errorMessage}</p>}
      {step === 1 && (
        <NumberSelector
          numbers={numbers}
          selectedNumbers={selectedNumbers}
          setSelectedNumbers={setSelectedNumbers}
          setStep={setStep}
          pricePerNumber={raffle.price_per_number}
        />
      )}
      {step === 2 && (
        <BuyerForm
          selectedNumbers={selectedNumbers}
          totalAmount={selectedNumbers.length * raffle.price_per_number}
          onBack={() => setStep(1)}
          onSubmit={handleCreateOrder}
        />
      )}
      {step === 3 && order && (
        <>
          <PaymentInstructions totalAmount={order.total_amount} expiresAt={order.expires_at} />
          <ReceiptUpload
            orderId={order.id}
            uploadToken={order.upload_token}
            expiresAt={order.expires_at}
            onSuccess={handleReceiptSuccess}
          />
        </>
      )}
      {step === 4 && order && <PurchaseSuccess order={order} onBackHome={resetPurchase} />}
    </main>
  );
}
