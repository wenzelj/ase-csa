import { useEffect, useState } from "react";
import { api } from "../api";

type ScopeSnapshot = { project_key: string; template: string; latest?: Record<string, any> | null; proposals: Record<string, any>[] };

function stateLabel(value: unknown): string {
  return ({ "not-prepared": "Not prepared", "needs-inputs": "Needs inputs", "ready-to-draft": "Ready to draft", drafting: "Drafting", "draft-ready": "Draft ready", "validation-blocked": "Validation blocked", "ready-to-build": "Ready to build", building: "Building", built: "Built", failed: "Failed" } as Record<string, string>)[String(value || "not-prepared")] || String(value || "Not prepared");
}

export function ScopeProposal({ system }: { system: string }) {
  const [snapshot, setSnapshot] = useState<ScopeSnapshot | null>(null);
  const [environment, setEnvironment] = useState("UAT");
  const [documentOwner, setDocumentOwner] = useState("");
  const [reviewers, setReviewers] = useState("");
  const [approvers, setApprovers] = useState("");
  const [documentRegister, setDocumentRegister] = useState("");
  const [programme, setProgramme] = useState("");
  const [catalogueApplicability, setCatalogueApplicability] = useState("Decision required");
  const [acceptance, setAcceptance] = useState("Not recorded");
  const [confirmBuild, setConfirmBuild] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const load = () => api<ScopeSnapshot>(`/api/systems/${encodeURIComponent(system)}/scope?environment=${environment}`).then(value => {
    setSnapshot(value);
    const fields = value.latest?.document_fields || {};
    const inputs = Object.fromEntries((value.latest?.project_inputs || []).map((item: any) => [item.field_name, item.value]));
    const reviewersValue = inputs.document_reviewers || fields.document_reviewers || fields.reviewers;
    const approversValue = inputs.document_approvers || fields.document_approvers || fields.approvers;
    if (!documentOwner && (inputs.document_owner || fields.document_owner)) setDocumentOwner(String(inputs.document_owner || fields.document_owner));
    if (!reviewers && reviewersValue) setReviewers(Array.isArray(reviewersValue) ? reviewersValue.join("\n") : String(reviewersValue));
    if (!approvers && approversValue) setApprovers(Array.isArray(approversValue) ? approversValue.join("\n") : String(approversValue));
    if (!documentRegister && (inputs.document_register || fields.document_register)) setDocumentRegister(String(inputs.document_register || fields.document_register));
    if (!programme && (inputs.programme || fields.programme)) setProgramme(String(inputs.programme || fields.programme));
    if (inputs.catalogue_decisions || fields.catalogue_applicability) setCatalogueApplicability(String(inputs.catalogue_decisions || fields.catalogue_applicability));
    if (inputs.acceptance || fields.acceptance) setAcceptance(String(inputs.acceptance || fields.acceptance));
  }).catch(e => setMessage(e.message));
  useEffect(() => { void load(); }, [system, environment]);
  async function prepare() {
    setBusy(true); setMessage("");
    try {
      const facts = { document_owner: documentOwner.trim() || "TBC — project input required",
        reviewers: reviewers.split("\n").map(value => value.trim()).filter(Boolean),
        approvers: approvers.split("\n").map(value => value.trim()).filter(Boolean),
        document_register: documentRegister.trim(), programme: programme.trim(),
        catalogue_applicability: catalogueApplicability.trim() || "Decision required", acceptance };
      const result = await api<Record<string, any>>(`/api/systems/${encodeURIComponent(system)}/scope/prepare`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ environment, facts }) });
      const detail = (result.diagnostics || []).map((x: any) => x.message).join(" ");
      setMessage(`${result.status === "READY" ? "Ready to draft" : stateLabel(result.status)}: ${detail || "context prepared; no document was created"}`);
      await load();
    } catch (e) { setMessage((e as Error).message); } finally { setBusy(false); }
  }
  async function build() {
    if (!latest?.proposal_id || !confirmBuild) return;
    setBusy(true); setMessage("");
    try {
      const result = await api<Record<string, any>>(`/api/systems/${encodeURIComponent(system)}/scope/${latest.proposal_id}/build`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ confirmed: true }) });
      setMessage(result.status === "BUILT" ? `Built: ${result.output}` : `${stateLabel(result.status)}: ${result.message || "build did not complete"}`);
      await load();
    } catch (e) { setMessage((e as Error).message); } finally { setBusy(false); }
  }
  const latest = snapshot?.latest;
  const missingInputs = latest?.missing_inputs || [];
  const buildBlocked = !latest || missingInputs.length > 0 || !["draft-ready", "ready-to-build"].includes(String(latest.state));
  return <section className="page scope-proposal-page"><header className="page-heading"><div><span>ChangeScope</span><h1>Scope Proposal</h1><p>Prepare and validate a reviewable scope proposal from the selected application assessment.</p></div></header>
    <div className="scope-readiness"><div><small>Application</small><strong>{system}</strong></div><div><small>Environment</small><select aria-label="Scope environment" value={environment} onChange={e => setEnvironment(e.target.value)}><option>UAT</option><option>PRD</option></select></div><div><small>State</small><strong>{stateLabel(latest?.state)}</strong><small>{latest?.state === "ready-to-draft" ? "The context is prepared. Drafting is the next step." : "Select an environment and prepare the context."}</small></div><button type="button" onClick={prepare} disabled={busy}>{busy ? "Preparing…" : "Prepare context"}</button></div>
    {message && <div className="pipeline-warning" role="status">{message}</div>}
    <div className="new-app-selection"><h2>Source and template</h2><p>Template: {snapshot?.template || "Loading…"}</p><p>Preparation is deterministic and does not modify the CSA or create a DOCX.</p></div>
    <div className="new-app-selection"><h2>Project inputs</h2><p>Enter confirmed project-control information. Use <code>TBC</code> when the value is not yet known; it remains visible as an unresolved decision.</p><label>Document owner<input aria-label="Document owner" value={documentOwner} onChange={e => setDocumentOwner(e.target.value)} placeholder="Name or TBC" /></label><label>Reviewers<textarea aria-label="Reviewers" value={reviewers} onChange={e => setReviewers(e.target.value)} placeholder="One person or team per line" /></label><label>Approvers<textarea aria-label="Approvers" value={approvers} onChange={e => setApprovers(e.target.value)} placeholder="One person or role per line" /></label><label>Document register values<input aria-label="Document register values" value={documentRegister} onChange={e => setDocumentRegister(e.target.value)} placeholder="Register ID and version" /></label><label>Programme wording<textarea aria-label="Programme wording" value={programme} onChange={e => setProgramme(e.target.value)} placeholder="Confirmed programme or change wording" /></label><label>Catalogue decisions<textarea aria-label="Catalogue decisions" value={catalogueApplicability} onChange={e => setCatalogueApplicability(e.target.value)} placeholder="Decision required, or list confirmed Applies/N/A decisions" /></label><label>Acceptance<select aria-label="Pilot acceptance" value={acceptance} onChange={e => setAcceptance(e.target.value)}><option>Not recorded</option><option>Accepted for drafting</option><option>Not accepted</option></select></label></div>
    {latest && <div className="new-app-selection"><h2>Readiness and provenance</h2><p className="scope-readiness-status">{latest.readiness?.status || stateLabel(latest.state)}</p>{missingInputs.length > 0 && <ul className="scope-missing-inputs">{missingInputs.map((item: any) => <li key={item.field}>{item.message}</li>)}</ul>}<dl className="scope-provenance">{Object.entries(latest.field_provenance || {}).map(([name, item]: [string, any]) => <div key={name}><dt>{name.replaceAll("_", " ")}</dt><dd>{item.source} · {item.status}</dd></div>)}</dl><label className="scope-build-confirm"><input type="checkbox" checked={confirmBuild} onChange={e => setConfirmBuild(e.target.checked)} /> I confirm this proposal is ready to build.</label><button type="button" onClick={build} disabled={busy || buildBlocked || !confirmBuild}>{busy ? "Building…" : "Build proposal"}</button></div>}
    {latest && <div className="new-app-selection"><h2>Proposal package</h2><p>Project: {latest.project_key} · Environment: {latest.environment}</p><p>Source hash: {latest.source_hash}</p><p>Template hash: {latest.template_hash}</p><p>Host groups: {latest.host_groups?.length || 0} · Catalogue items: {latest.items?.length || 0}</p></div>}
  </section>;
}
