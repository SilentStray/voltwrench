import type { Applicability, AttrStatus } from "../api";

export function StatusPill({ status }: { status: AttrStatus }) {
  const map: Record<AttrStatus, [string, string]> = {
    verified: ["ok", "verified"], user_supplied: ["info", "you entered"], inferred: ["warn", "inferred"],
    unknown: ["neutral", "unknown"],
  };
  const [cls, label] = map[status] ?? ["neutral", status];
  return <span className={`pill ${cls}`} title={`Attribute status: ${status}`}>{label}</span>;
}

export function ApplicabilityPill({ a }: { a: Applicability }) {
  const map: Record<string, [string, string]> = {
    applies: ["ok", "applies to your car"], unrestricted: ["info", "not variant-specific"],
    uncertain: ["warn", "applicability uncertain"], not_applicable: ["danger", "not for your car"],
    referenced: ["info", "referenced by applicable procedure"],
  };
  const [cls, label] = map[a.verdict] ?? ["neutral", a.verdict];
  return <span className={`pill ${cls}`} title={a.explanation}>{label}</span>;
}

export function AuthorityPill({ authority }: { authority: string }) {
  if (authority === "official") return <span className="pill official">official</span>;
  if (authority === "government") return <span className="pill official">government</span>;
  if (authority === "community") return <span className="pill community" title="Community information is not a manufacturer procedure">community</span>;
  return <span className="pill neutral">{authority}</span>;
}

export function Spinner({ label }: { label?: string }) {
  return <span className="row"><span className="spinner" aria-hidden />{label && <span className="muted">{label}</span>}</span>;
}

export function ErrorText({ error }: { error: string | null }) {
  return error ? <div className="error" role="alert">{error}</div> : null;
}

export const RISK_CLASS = (lvl?: number) => (lvl ? `l${lvl}` : "l2");
