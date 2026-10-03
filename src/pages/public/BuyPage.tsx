import { useCallback, useEffect, useRef, useState } from "react";
import axios from "axios";
import { useLocation, useNavigate } from "react-router-dom";
import { api, getApiErrorMessage } from "../../api";
import { raffleSite } from "../../config/site";
import { getRemainingSeconds, parseUtcTimestamp } from "../../utils/countdown";
import { canContinuePublicOrder } from "../../utils/orderRecovery";
import { startOrderStatusPolling } from "../../utils/orderStatusPolling";
import { formatPublicTicketCode } from "../../utils/ticketCode";
import type { Order, PublicTicketSnapshot, PurchaseMode, Raffle, RaffleNumber } from "../../types/purchase";
import { BuyerForm } from "../../components/purchase/BuyerForm";
import { NumberSelector } from "../../components/purchase/NumberSelector";
import { PaymentInstructions } from "../../components/purchase/PaymentInstructions";
import { PurchaseProgress } from "../../components/purchase/PurchaseProgress";
import { PurchaseSuccess } from "../../components/purchase/PurchaseSuccess";
import { ReceiptUpload } from "../../components/purchase/ReceiptUpload";
import { NumberSelectorSkeleton } from "../../components/skeletons/LoadingSkeletons";
import styles from "./BuyPage.module.css";

type Step = 1 | 2 | 3 | 4;
type RecoveryNotice = "expired" | "unavailable" | "closed" | null;

function responseStatus(error: unknown): number | undefined {
  return axios.isAxiosError(error) ? error.response?.status : undefined;
}

export default function BuyPage() {
  const navigate = useNavigate();
  const location = useLocation();
  const [numbers, setNumbers] = useState<RaffleNumber[]>([]);
  const [selectedNumbers, setSelectedNumbers] = useState<string[]>([]);
  const [raffle, setRaffle] = useState<Raffle | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [step, setStep] = useState<Step>(1);
  const [order, setOrder] = useState<Order | null>(null);
  const [errorMessage, setErrorMessage] = useState("");
  const [recoveryNotice, setRecoveryNotice] = useState<RecoveryNotice>(null);
  const [serverTimeOffsetMs, setServerTimeOffsetMs] = useState(0);
  const [secondsLeft, setSecondsLeft] = useState(0);
  const [isVerifyingReservation, setIsVerifyingReservation] = useState(false);
  const [verificationError, setVerificationError] = useState("");
  const [ticketStatusError, setTicketStatusError] = useState("");
  const verificationInFlight = useRef(false);
  const nextVerificationAt = useRef(0);
  const freshPurchaseNavigation = useRef(
    (location.state as { startNewPurchase?: boolean } | null)?.startNewPurchase === true,
  );
  const freshPurchaseLoadStarted = useRef(false);

  const refreshNumbers = useCallback(async () => {
    const response = await api.get<RaffleNumber[]>(`/raffles/${raffleSite.id}/numbers`);
    setNumbers(response.data);
    setSelectedNumbers((current) =>
      current.filter((number) => response.data.some((item) => item.number === number && item.status === "AVAILABLE")),
    );
    return response.data;
  }, []);

  const applyServerOrder = useCallback((serverOrder: Order) => {
    const serverTime = parseUtcTimestamp(serverOrder.server_time);
    if (serverTime !== null) {
      setServerTimeOffsetMs(serverTime - Date.now());
      setSecondsLeft(getRemainingSeconds(serverOrder.expires_at, serverTime));
    }
    setOrder((current) => {
      if (current?.id !== serverOrder.id) return serverOrder;
      return {
        ...serverOrder,
        buyer_name: serverOrder.buyer_name ?? current.buyer_name,
        buyer_phone: serverOrder.buyer_phone ?? current.buyer_phone,
        buyer_email: serverOrder.buyer_email ?? current.buyer_email,
      };
    });
  }, []);

  const handleExpiredReservation = useCallback(() => {
    setOrder(null);
    setStep(1);
    setSelectedNumbers([]);
    setSecondsLeft(0);
    setVerificationError("");
    setRecoveryNotice("expired");
    void refreshNumbers().catch(() => undefined);
  }, [refreshNumbers]);

  const handleUnavailableReservation = useCallback(() => {
    setOrder(null);
    setStep(1);
    setSelectedNumbers([]);
    setSecondsLeft(0);
    setRecoveryNotice("unavailable");
    void refreshNumbers().catch(() => undefined);
  }, [refreshNumbers]);

  const checkReservation = useCallback(async () => {
    if (verificationInFlight.current) return;
    verificationInFlight.current = true;
    setIsVerifyingReservation(true);
    setVerificationError("");
    try {
      const response = await api.get<Order>("/orders/recovery");
      applyServerOrder(response.data);
      if (response.data.status !== "PENDING_PAYMENT" && response.data.receipt) {
        setStep(4);
        setTicketStatusError("");
      }
      nextVerificationAt.current = 0;
    } catch (error: unknown) {
      if (responseStatus(error) === 410) {
        handleExpiredReservation();
      } else if (responseStatus(error) === 404) {
        handleUnavailableReservation();
      } else {
        setVerificationError("No fue posible confirmar la vigencia con el servidor. La carga queda pausada; vuelve a verificar antes de enviar.");
        nextVerificationAt.current = Date.now() + 5000;
      }
    } finally {
      verificationInFlight.current = false;
      setIsVerifyingReservation(false);
    }
  }, [applyServerOrder, handleExpiredReservation, handleUnavailableReservation]);

  const loadPurchaseData = useCallback(async (skipRecovery = false) => {
    setLoading(true);
    setLoadError("");
    try {
      const raffleResponse = await api.get<Raffle>(`/raffles/${raffleSite.id}`);
      setRaffle(raffleResponse.data);

      let recoveredOrder: Order | null = null;
      let recoveredExpiredOrder = false;
      let recoveredClosedOrder = false;
      if (!skipRecovery) {
        try {
          recoveredOrder = (await api.get<Order>("/orders/recovery")).data;
          if (!canContinuePublicOrder(recoveredOrder.status)) {
            recoveredClosedOrder = true;
            try {
              await api.delete("/orders/recovery");
            } catch {
              // A new order will rotate this terminal credential if the cleanup request is unavailable.
            }
            recoveredOrder = null;
          }
        } catch (error: unknown) {
          if (responseStatus(error) === 410) recoveredExpiredOrder = true;
          else if (responseStatus(error) !== 404) throw error;
        }
      }

      const numbersResponse = await api.get<RaffleNumber[]>(`/raffles/${raffleSite.id}/numbers`);
      setNumbers(numbersResponse.data);
      if (recoveredOrder) {
        applyServerOrder(recoveredOrder);
        setStep(recoveredOrder.status === "PENDING_PAYMENT" || recoveredOrder.status === "RESERVATION" ? 3 : 4);
      } else if (recoveredExpiredOrder) {
        setRecoveryNotice("expired");
      } else if (recoveredClosedOrder) {
        setRecoveryNotice("closed");
      }
    } catch (error: unknown) {
      setLoadError(getApiErrorMessage(error, "No fue posible cargar la información de la rifa."));
    } finally {
      setLoading(false);
    }
  }, [applyServerOrder]);

  const retryPurchaseData = () => {
    void loadPurchaseData();
  };

  useEffect(() => {
    if (freshPurchaseNavigation.current) {
      navigate("/comprar", { replace: true, state: null });
      if (!freshPurchaseLoadStarted.current) {
        freshPurchaseLoadStarted.current = true;
        void loadPurchaseData(true);
      }
      return;
    }
    // oxlint-disable-next-line react/set-state-in-effect -- This route restores its state from the server.
    void loadPurchaseData();
  }, [loadPurchaseData, navigate]);

  useEffect(() => {
    const expiresAt = order?.expires_at;
    const orderStatus = order?.status;
    if (step !== 3 || !expiresAt || !orderStatus || !["PENDING_PAYMENT", "RESERVATION"].includes(orderStatus)) return;
    const updateTimer = () => {
      const remaining = getRemainingSeconds(expiresAt, Date.now() + serverTimeOffsetMs);
      setSecondsLeft(remaining);
      if (remaining === 0 && Date.now() >= nextVerificationAt.current) {
        nextVerificationAt.current = Date.now() + 5000;
        void checkReservation();
      }
    };
    updateTimer();
    const timer = window.setInterval(updateTimer, 1000);
    return () => window.clearInterval(timer);
  }, [checkReservation, order?.expires_at, order?.status, serverTimeOffsetMs, step]);

  useEffect(() => {
    const isPaymentStep = step === 3 && (order?.status === "PENDING_PAYMENT" || order?.status === "RESERVATION");
    const isReviewTicket = step === 4 && order?.status === "PENDING_REVIEW";
    if ((!isPaymentStep && !isReviewTicket) || !order) return;

    let active = true;
    const controller = new AbortController();
    const refreshTicketStatus = async () => {
      try {
        const response = await api.post<PublicTicketSnapshot>(
          "/orders/lookup",
          { code: formatPublicTicketCode(order) },
          { signal: controller.signal },
        );
        if (!active || response.data.code !== formatPublicTicketCode(order)) return;
        setTicketStatusError("");
        if (response.data.status === order.status) return;
        if (isPaymentStep && response.data.status === "EXPIRED") {
          handleExpiredReservation();
          return;
        }
        setOrder((current) => current?.id === order.id
          ? {
              ...current,
              status: response.data.status,
              total_amount: response.data.total_amount,
              created_at: response.data.created_at,
              items: response.data.items,
            }
          : current);
        if (isPaymentStep && !["PENDING_PAYMENT", "RESERVATION"].includes(response.data.status)) {
          setStep(4);
        }
      } catch {
        if (active && !controller.signal.aborted) {
          setTicketStatusError("No pudimos actualizar el estado ahora. Esta boleta muestra el último estado confirmado por el servidor.");
        }
      }
    };
    const stopPolling = startOrderStatusPolling(refreshTicketStatus);
    return () => {
      active = false;
      controller.abort();
      stopPolling();
    };
  }, [handleExpiredReservation, order, step]);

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

  const handleCreateOrder = async (
    name: string,
    phone: string,
    email: string | undefined,
    privacyConsent: true,
    purchaseMode: PurchaseMode,
  ) => {
    setErrorMessage("");
    setRecoveryNotice(null);
    try {
      const response = await api.post<Order>("/orders", {
        buyer_name: name,
        buyer_phone: phone,
        buyer_email: email || null,
        numbers: selectedNumbers,
        privacy_consent: privacyConsent,
        purchase_mode: purchaseMode,
      });
      applyServerOrder({
        ...response.data,
        buyer_name: name,
        buyer_phone: phone,
        buyer_email: email || null,
      });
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
    setTicketStatusError("");
    setStep(4);
  };

  const resetPurchase = () => {
    setOrder(null);
    setSelectedNumbers([]);
    setErrorMessage("");
    setRecoveryNotice(null);
    setStep(1);
    void refreshNumbers().catch(() => undefined);
    navigate("/");
  };

  const startNewPurchase = async () => {
    setErrorMessage("");
    setOrder(null);
    setSelectedNumbers([]);
    setTicketStatusError("");
    setSecondsLeft(0);
    setRecoveryNotice(null);
    setStep(1);
    try {
      await refreshNumbers();
    } catch {
      setErrorMessage("No pudimos actualizar la disponibilidad. Puedes volver a intentarlo antes de continuar.");
    }
    navigate("/comprar", { replace: true });
  };

  if (loading) return <main className={styles.container}><NumberSelectorSkeleton /></main>;
  if (loadError || !raffle) {
    return (
      <main className={styles.container}>
        <p className={styles.error} role="alert">{loadError || "No se encontró la rifa."}</p>
        <button className={styles.retryButton} type="button" onClick={retryPurchaseData}>Intentar de nuevo</button>
      </main>
    );
  }

  const orderNumbers = order?.items.map((item) => item.number) ?? [];
  const canUpload = step === 3 && secondsLeft > 0 && !isVerifyingReservation;

  return (
    <main className={styles.container}>
      <PurchaseProgress currentStep={step} />
      {recoveryNotice === "expired" && (
        <div className={styles.notice} role="alert">
          <strong>La reserva venció.</strong> Se cumplió el plazo para pagar y enviar el comprobante, y los números fueron liberados. Elige números disponibles para volver a empezar.
        </div>
      )}
      {recoveryNotice === "unavailable" && (
        <div className={styles.notice} role="alert">
          No fue posible recuperar esa reserva. Vuelve a consultar la disponibilidad y elige números para iniciar una nueva compra.
        </div>
      )}
      {recoveryNotice === "closed" && (
        <div className={styles.notice} role="status">
          Tu compra anterior ya finalizó. Puedes elegir nuevos números para iniciar otra compra.
        </div>
      )}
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
          drawDate={raffleSite.drawDate}
          onBack={() => setStep(1)}
          onSubmit={handleCreateOrder}
        />
      )}
      {step === 3 && order && (
        <>
          <PaymentInstructions
            numbers={orderNumbers}
            totalAmount={order.total_amount}
            publicCode={order.public_code}
            expiresAt={order.expires_at}
            reserveForLater={order.status === "RESERVATION"}
            secondsLeft={secondsLeft}
            isVerifying={isVerifyingReservation}
            verificationError={verificationError}
            onRetryVerification={() => {
              nextVerificationAt.current = 0;
              void checkReservation();
            }}
          />
          <ReceiptUpload
            orderId={order.id}
            canUpload={canUpload}
            isCheckingReservation={isVerifyingReservation}
            onSuccess={handleReceiptSuccess}
            onExpired={handleExpiredReservation}
          />
        </>
      )}
      {step === 4 && order && (
        <PurchaseSuccess
          order={order}
          statusError={ticketStatusError}
          onBackHome={resetPurchase}
          onNewPurchase={startNewPurchase}
        />
      )}
    </main>
  );
}
