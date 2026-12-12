/** Stop 1: connect with one line, then see what one call looks like. The setup lines are the same as the connect guide inside the app. */
import { CONNECT } from "../copy";
import { Chapter, Lede } from "../parts";
import { Receipt } from "../Receipt";

export function Connect({ calm }: { calm: boolean }) {
  return (
    <Chapter n={1} rule={CONNECT.rule} mode="calls" pose="stand" title={CONNECT.title}>
      <Lede>
        {CONNECT.lede} <b>{CONNECT.ledeBold}</b>
      </Lede>
      <div className="code rv d1" role="img" aria-label={CONNECT.codeLabel}>
        <div>
          <span className="c">{CONNECT.codeInstall}</span>
        </div>
        <div>
          <span className="p">$ </span>
          {CONNECT.codeInstallCmd}
        </div>
        <div>
          <span className="c">{CONNECT.codeOnce}</span>
        </div>
        <div>
          {CONNECT.codeLine1}
        </div>
        <div>
          {CONNECT.codeLine2}
          <span className="cur" />
        </div>
        <div>
          <span className="c">{CONNECT.codeOr}</span>
        </div>
      </div>
      <Receipt calm={calm} />
    </Chapter>
  );
}
