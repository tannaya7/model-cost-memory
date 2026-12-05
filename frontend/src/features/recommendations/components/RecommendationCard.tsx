import type { Forecast, ModelEvidence, Recommendation, Verdict } from "../../../shared/api/types";
import { volumeWords, wrongAnswerWords } from "../../../screens/forecastText";
import { Badge } from "../../../shared/components/Badge";
import { Card } from "../../../shared/components/Card";
import { CountUp } from "../../../shared/motion/CountUp";
import { EvidenceBadge } from "../../jobs/components/EvidenceBadge";
import { findModel, range } from "../evidence";
import { serverText } from "../../projects/moneyWording";
import { useBillingMode } from "../../projects/hooks/useBillingMode";
import { AI_SUMMARY_NOTE } from "../../../screens/job/VerdictTab";

export function getVerdictChip(verdict: Verdict, lighter = false) {
  switch (verdict) {
    case "DOWNGRADE":
      return <Badge tone="ok">{lighter ? "Lighter model available" : "Cheaper model available"}</Badge>;
    case "SWITCH":
      return <Badge tone="warn">Switch model</Badge>;
    case "HOLD":
      return <Badge tone="neutral">Keep current model</Badge>;
    case "INSUFFICIENT_EVIDENCE":
      return <Badge tone="neutral">Not enough checked answers yet</Badge>;
  }
}

function ModelNumbers({ label, model }: { label: string; model: ModelEvidence }) {
  return (
    <div className="space-y-2 rounded-card border border-rule bg-bg p-4">
      <div className="flex items-center justify-between">
        <span className="text-xs font-semibold uppercase tracking-wider text-dim">{label}</span>
        <span className="font-mono text-xs font-bold text-ink">{model.model}</span>
      </div>
      <div className="grid grid-cols-2 gap-3 pt-1">
        <div>
          <div className="text-xs text-dim">Correct answers</div>
          <div className="font-mono text-lg font-bold text-ink">
            {model.weighted_pass_rate !== null ? (
              <CountUp value={model.weighted_pass_rate * 100} decimals={1} suffix="%" />
            ) : (
              "-"
            )}
          </div>
          {range(model) && <div className="font-mono text-[11px] text-dim">likely {range(model)}</div>}
        </div>
        <div>
          <div className="text-xs text-dim">{useBillingMode().mode === "per_use" ? "Cost per correct answer" : "Cost per correct answer, at list prices"}</div>
          <div className="font-mono text-lg font-bold text-ink">
            {model.cost_per_success_usd !== null ? (
              <CountUp value={model.cost_per_success_usd} decimals={4} prefix="$" />
            ) : (
              "-"
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

function ForecastPanel({ forecast, model }: { forecast: Forecast; model?: string | null }) {
  const saving = forecast.monthly_saving_usd;
  const words = wrongAnswerWords(forecast);
  return (
    <div className="space-y-3 rounded-card border border-rule bg-bg p-4">
      <div>
        <div className={`text-2xl font-bold tracking-tight ${saving >= 0 ? "text-ok" : "text-warn"}`}>
          {saving >= 0 ? "Save " : "Your bill would rise by "}
          <CountUp value={Math.abs(saving)} decimals={2} prefix="$" />
          {" a month"}
        </div>
        <p className="mt-0.5 text-xs text-dim">{volumeWords(forecast, model).replace(/^b/, "B")}</p>
      </div>
      <div className="text-xs font-medium">
        <span className={forecast.extra_failures_per_month > 0 ? "text-warn" : "text-ok"}>{words.headline.replace(/^a/, "A")}</span>
        <span className="text-dim">{" "}({words.range})</span>
      </div>
      <p className="text-xs text-dim">Estimate, not a promise. It assumes next month looks like the last 30 days.</p>
    </div>
  );
}

export function RecommendationCard({ recommendation }: { recommendation: Recommendation }) {
  const { mode: billing } = useBillingMode();
  const summary = serverText(recommendation.summary, billing, null);
  const { verdict, warnings, progress, next_step, rules, models, current, recommended } = recommendation;
  const recommendedStats = findModel(recommendation, recommended?.model);
  const currentStats = findModel(recommendation, current?.model);

  let headline: string;
  if (verdict === "DOWNGRADE" || verdict === "SWITCH") {
    headline = `Use ${recommended?.model ?? "the recommended model"} instead of ${current?.model ?? "the current model"}`;
  } else if (verdict === "HOLD") {
    headline = `Keep using ${current?.model ?? "the current model"}`;
  } else {
    headline = `Still learning about ${recommendation.job}`;
  }

  const highestWeight = models.reduce((max, m) => Math.max(max, m.evidence_weight), 0);
  const progressPct = Math.round(progress * 100);

  return (
    <Card className="space-y-5">
      {/* Header: Chip & Headline */}
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <h2 className="text-xl font-bold tracking-tight text-ink">{headline}</h2>
        <div>{getVerdictChip(verdict, billing === "subscription")}</div>
      </div>
      {/* A pass rate that rests on rule checks says so, so a format check is never read as correctness */}
      {recommendation.evidence?.check && <EvidenceBadge kind={recommendation.evidence.check.kind} label={recommendation.evidence.check.label} />}

      {/* Optional plain-English summary, written from the figures below and never deciding anything */}
      {summary && (
        <div className="rounded-card border border-accent/20 bg-accent-soft p-3 text-sm text-ink">
          <p>{summary}</p>
          <p className="mt-1 text-[11px] text-muted">{AI_SUMMARY_NOTE}</p>
        </div>
      )}

      {/* Warnings List with warn-colored left border */}
      {warnings.length > 0 && (
        <div className="space-y-2">
          {warnings.map((warn, i) => (
            <div
              key={i}
              className="rounded-r-md border-l-4 border-warn bg-warn-soft p-3 text-xs font-medium text-warn"
            >
              {warn}
            </div>
          ))}
        </div>
      )}

      {/* Side-by-side Numbers: Recommended vs Current (one panel when they are the same model) */}
      {verdict !== "INSUFFICIENT_EVIDENCE" && recommendedStats && (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <ModelNumbers
            label={currentStats === recommendedStats ? "Current and recommended" : "Recommended"}
            model={recommendedStats}
          />
          {currentStats && currentStats !== recommendedStats && (
            <ModelNumbers label="Current" model={currentStats} />
          )}
        </div>
      )}

      {/* Savings Forecast Panel */}
      {recommendation.forecast && billing !== "subscription" && (
        <ForecastPanel forecast={recommendation.forecast} model={recommendation.current?.model} />
      )}

      {/* Progress Bar for INSUFFICIENT_EVIDENCE */}
      {verdict === "INSUFFICIENT_EVIDENCE" && (
        <div className="space-y-2 rounded-card border border-rule bg-bg p-4">
          <div className="flex items-center justify-between text-xs font-semibold">
            <span className="text-ink">
              {highestWeight.toFixed(1)} of {rules.evidence_floor} checked answers needed (recent ones count more)
            </span>
            <span className="font-mono text-dim">{progressPct}%</span>
          </div>
          <div className="h-2.5 w-full overflow-hidden rounded-full bg-skeleton">
            <div
              className="h-full rounded-full bg-accent transition-all duration-300"
              style={{ width: `${progressPct}%` }}
            />
          </div>
        </div>
      )}

      {/* With trial candidates the AI task page shows the next step beside the buttons that start them. */}
      {next_step && recommendation.retest_candidates.length === 0 && (
        <p className="text-xs text-dim italic">{next_step}</p>
      )}
    </Card>
  );
}
