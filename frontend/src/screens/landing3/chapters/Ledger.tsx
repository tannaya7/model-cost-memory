/** Stop 7: the end of the river. One honest list of what you spend and what could be saved; the total counts up while embers settle into it. */
import { LEDGER } from "../copy";
import { Cta } from "../Hero";
import { Chapter, Lede } from "../parts";

export function Ledger({ signedIn }: { signedIn: boolean }) {
  return (
    <Chapter n={7} rule={LEDGER.rule} mode="savings" pose="catch" title={LEDGER.title}>
      <Lede>{LEDGER.lede}</Lede>
      <div className="ledger rv" id="led">
        {LEDGER.rows.map(([label, amount]) => (
          <div className="lr" key={label}>
            <span>{label}</span>
            <span className="dots" />
            <b>{amount}</b>
          </div>
        ))}
        <div className="lr tot">
          <span className="t">
            {LEDGER.totalLabel}
            <br />
            <span style={{ fontWeight: 400, textTransform: "none", letterSpacing: 0, color: "var(--mute)" }}>{LEDGER.totalSub}</span>
          </span>
          <span className="dots" />
          <span>
            <span className="n2">
              $<span id="cnt" data-to={LEDGER.total}>{LEDGER.total.toLocaleString("en-US")}</span>
            </span>
            <span className="est">{LEDGER.est}</span>
          </span>
        </div>
      </div>
      <Cta signedIn={signedIn} style={{ marginTop: 44 }} />
    </Chapter>
  );
}

