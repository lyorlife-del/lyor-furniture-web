import { money, type Breakdown } from "@/lib/types";
export function PriceSummary({ breakdown, buyEnabled = false }: { breakdown: Breakdown; buyEnabled?: boolean }) {
  return (
    <>
      <div className="summary-row">
        <span>{buyEnabled ? "Items · first month / purchase" : "Items · first month"}</span>
        <span>{money(breakdown.subtotalPaise)}</span>
      </div>
      <div className="summary-row">
        <span>Refundable deposit · demo</span>
        <span>{money(breakdown.depositPaise)}</span>
      </div>
      <div className="summary-row">
        <span>Demo delivery fee</span>
        <span>{money(breakdown.deliveryPaise)}</span>
      </div>
      <div className="summary-row">
        <span>Demo GST (18%)</span>
        <span>{money(breakdown.gstPaise)}</span>
      </div>
      <div className="summary-row summary-total">
        <span>Due now · demo</span>
        <span>{money(breakdown.totalPaise)}</span>
      </div>
      <p className="small-note">Synthetic policy. Nothing is charged.</p>
    </>
  );
}
