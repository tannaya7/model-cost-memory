import { PEOPLE } from "../copy";
import { Explain } from "../shared/Explain";

const R = PEOPLE.rolesTable;

/** What each role can do. The last two rows are fixed and locked: nobody can read what people typed, and nobody sees one person's use. */
export function RolesMatrix() {
  return (
    <section aria-label={R.heading} className="min-w-0" data-testid="roles-matrix">
      <div className="mb-2 flex items-center gap-2">
        <h2 className="text-lg font-semibold">{R.heading}</h2>
        <Explain id="people.roles" about={R.heading} />
      </div>
      <div className="max-w-full overflow-x-auto rounded-[12px] border border-rule">
        <table className="w-full min-w-0 border-collapse text-sm">
          <thead>
            <tr className="bg-surface-2 text-left text-xs font-semibold text-dim">
              <th scope="col" className="sticky left-0 bg-surface-2 px-3 py-2">{R.roleCol}</th>
              {R.cols.map((c) => <th key={c} scope="col" className="px-3 py-2">{c}</th>)}
            </tr>
          </thead>
          <tbody>
            {[...R.rows, R.own].map((row) => (
              <tr key={row[0]} className="border-t border-rule">
                <th scope="row" className="sticky left-0 bg-surface px-3 py-2 text-left font-medium">{row[0]}</th>
                {row.slice(1).map((v, i) => <td key={i} className="px-3 py-2 text-dim">{v}</td>)}
              </tr>
            ))}
            {[R.never1, R.never2].map((row) => (
              <tr key={row[0]} className="border-t border-rule bg-surface-2/60" data-locked="true">
                <th scope="row" className="sticky left-0 bg-surface-2 px-3 py-2 text-left font-medium">{row[0]}</th>
                <td colSpan={R.cols.length} className="px-3 py-2 font-semibold text-ink">{row[1]} (locked)</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="mt-2 text-[13px] text-dim">{R.locked}</p>
    </section>
  );
}
