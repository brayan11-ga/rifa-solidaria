import { Skeleton, SkeletonButton, SkeletonText } from "./Skeleton";
import skeletonStyles from "./LoadingSkeletons.module.css";
import selectorStyles from "../purchase/NumberSelector.module.css";
import navigationStyles from "../purchase/NumberBlockNavigation.module.css";
import gridStyles from "../purchase/NumberGrid.module.css";
import summaryStyles from "../purchase/PurchaseSummary.module.css";
import adminStyles from "../../pages/admin/Admin.module.css";

export function SkeletonNumberGrid({ count = 100 }: { count?: number }) {
  return (
    <div className={gridStyles.grid} aria-hidden="true">
      {Array.from({ length: count }, (_, index) => (
        <Skeleton key={index} className={gridStyles.skeletonCell} />
      ))}
    </div>
  );
}

function LegendSkeleton() {
  return (
    <ul className={selectorStyles.legend} aria-hidden="true">
      {Array.from({ length: 4 }, (_, index) => (
        <li key={index}>
          <Skeleton width="0.85rem" height="0.85rem" />
          <SkeletonText width="4.5rem" height="0.8rem" />
        </li>
      ))}
    </ul>
  );
}

function NumberNavigationSkeleton() {
  return (
    <nav className={`${navigationStyles.navigation} ${skeletonStyles.navigationSkeleton}`} aria-hidden="true">
      <div><SkeletonButton width="7.5rem" /></div>
      <div><SkeletonText width="8.5rem" /></div>
      <div><SkeletonButton width="7.5rem" /></div>
    </nav>
  );
}

function PurchaseSummarySkeleton() {
  return (
    <div className={summaryStyles.summaryBar} aria-hidden="true">
      <div className={summaryStyles.info}>
        <SkeletonText width="11rem" />
        <SkeletonText width="13rem" />
        <SkeletonText width="7rem" height="1.1rem" />
      </div>
      <SkeletonButton width="140px" className={skeletonStyles.summaryButton} />
    </div>
  );
}

export function NumberSelectorSkeleton() {
  return (
    <section className={selectorStyles.container} role="status" aria-label="Cargando números disponibles" aria-busy="true">
      <SkeletonText className={selectorStyles.title} width="min(65%, 25rem)" height="2.5rem" />
      <div className={`${selectorStyles.description} ${skeletonStyles.descriptionSkeleton}`} aria-hidden="true">
        <SkeletonText width="min(80%, 34rem)" />
        <SkeletonText width="min(58%, 24rem)" />
      </div>
      <div className={selectorStyles.controls} aria-hidden="true">
        <SkeletonText className={selectorStyles.searchLabel} width="8rem" />
        <Skeleton height="48px" />
        <div className={selectorStyles.filterGroup}>
          <SkeletonButton width="5rem" height="44px" />
          <SkeletonButton width="7rem" height="44px" />
          <SkeletonButton width="7rem" height="44px" />
        </div>
      </div>
      <LegendSkeleton />
      <NumberNavigationSkeleton />
      <SkeletonNumberGrid />
      <PurchaseSummarySkeleton />
    </section>
  );
}

export function ManualSaleSelectorSkeleton() {
  return (
    <section className={skeletonStyles.manualSelector} role="status" aria-label="Cargando números disponibles" aria-busy="true">
      <SkeletonText className={adminStyles.pageTitle} width="min(75%, 28rem)" height="2.4rem" />
      <div className={skeletonStyles.manualDescription} aria-hidden="true">
        <SkeletonText width="min(90%, 42rem)" />
        <SkeletonText width="min(70%, 32rem)" />
      </div>
      <LegendSkeleton />
      <NumberNavigationSkeleton />
      <SkeletonNumberGrid />
      <div className={adminStyles.manualSelectionSummary} aria-hidden="true">
        <SkeletonText width="10rem" />
      </div>
    </section>
  );
}

export function AdminDashboardSkeleton({ cardCount }: { cardCount: number }) {
  return (
    <section role="status" aria-label="Cargando resumen administrativo" aria-busy="true">
      <SkeletonText className={adminStyles.pageTitle} width="16rem" height="2.4rem" />
      <SkeletonButton width="12rem" height="58px" className={skeletonStyles.dashboardActionSkeleton} />
      <div className={adminStyles.cardGrid} aria-hidden="true">
        {Array.from({ length: cardCount }, (_, index) => (
          <article key={index} className={adminStyles.card}>
            <SkeletonText width="65%" />
            <SkeletonText width="45%" height="2rem" />
          </article>
        ))}
      </div>
      <section className={adminStyles.activitySection} aria-hidden="true">
        <div className={adminStyles.sectionHeading}>
          <SkeletonText width="12rem" height="1.4rem" />
          {cardCount === 6 && <SkeletonText width="9rem" />}
        </div>
        <ul className={adminStyles.activityList}>
          {Array.from({ length: 3 }, (_, index) => (
            <li key={index}>
              <SkeletonText width="min(55%, 20rem)" />
              <SkeletonText width="8rem" />
            </li>
          ))}
        </ul>
      </section>
    </section>
  );
}

export function AdminRecordListSkeleton({ label, count = 4 }: { label: string; count?: number }) {
  return (
    <div role="status" aria-label={label} aria-busy="true">
      <ul className={adminStyles.recordList} aria-hidden="true">
        {Array.from({ length: count }, (_, index) => (
          <li key={index} className={adminStyles.recordCard}>
            <div className={adminStyles.recordHeader}>
              <SkeletonText width="8rem" />
              <Skeleton width="6rem" height="1.6rem" />
            </div>
            <SkeletonText className={skeletonStyles.recordLine} width="58%" />
            <SkeletonText className={skeletonStyles.recordLine} width="76%" />
            <div className={adminStyles.recordFooter}>
              <SkeletonText width="7rem" />
              <SkeletonText width="6rem" />
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function AdminOrderDetailSkeleton() {
  return (
    <section role="status" aria-label="Cargando detalle de la orden" aria-busy="true">
      <SkeletonText className={adminStyles.pageTitle} width="14rem" height="2.4rem" />
      <p className={skeletonStyles.orderCode}><SkeletonText width="12rem" /></p>
      <article className={adminStyles.detailCard} aria-hidden="true">
        <div className={adminStyles.detailGrid}>
          {[0, 1].map((column) => (
            <div key={column} className={skeletonStyles.detailLines}>
              {Array.from({ length: 4 }, (_, index) => (
                <SkeletonText key={index} width={`${70 + (index % 2) * 15}%`} />
              ))}
            </div>
          ))}
        </div>
      </article>
    </section>
  );
}
