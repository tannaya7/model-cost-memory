import { useNavigate } from "react-router-dom";
import { SHARED, HINTS } from "../copy";

/** The company's name; a list to switch when the person is in more than one company. */
export function CompanySwitcher({ orgName, companies, orgId, demo }: { orgName: string; companies: Array<{ id: string; name: string }>; orgId: string; demo: boolean }) {
  const navigate = useNavigate();
  if (demo || companies.length < 2) return <p className="truncate text-sm font-semibold text-white">{orgName}</p>;
  return (
    <label className="block min-w-0">
      <span className="sr-only">{SHARED.companySwitcher}</span>
      <select
        value={orgId}
        title={HINTS["shared.switcher"]}
        onChange={(e) => navigate(`/company/${e.target.value}/home`)}
        className="w-full min-w-0 rounded-[8px] border border-white/25 bg-[#0d1a3d] px-2 py-1.5 text-sm font-semibold text-white focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#4fd0ee]"
      >
        {companies.map((c) => (
          <option key={c.id} value={c.id}>{c.name}</option>
        ))}
      </select>
    </label>
  );
}
