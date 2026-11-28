import React, { useEffect, useState } from 'react';

const cardStyle = {
  background: '#111827',
  border: '1px solid #1f2937',
  borderRadius: '10px',
  padding: '18px',
  marginBottom: '18px',
};

const inputStyle = {
  padding: 10,
  borderRadius: 6,
  border: '1px solid #334155',
  background: '#0f172a',
  color: '#fff',
};

export default function App() {
  const [status, setStatus] = useState(null);
  const [scans, setScans] = useState([]);
  const [activeScan, setActiveScan] = useState(null);
  const [wafInput, setWafInput] = useState("GET /users?id=1' OR 1=1 --");
  const [wafResult, setWafResult] = useState(null);

  const [repoName, setRepoName] = useState('');
  const [branch, setBranch] = useState('main');
  const [owned, setOwned] = useState(false);
  const [zipFile, setZipFile] = useState(null);
  const [scanning, setScanning] = useState(false);
  const [errorMsg, setErrorMsg] = useState('');
  const [infraDesc, setInfraDesc] = useState('2 EC2 instances, PostgreSQL RDS, load balancer, auto scaling');
  const [deployPlan, setDeployPlan] = useState(null);
  const [auditVerify, setAuditVerify] = useState(null);
  const [automl, setAutoml] = useState(null);
  const [activeTab, setActiveTab] = useState('supervised');
  const [datasetRepo, setDatasetRepo] = useState('swisskyrepo/PayloadsAllTheThings');
  const [training, setTraining] = useState(false);

  const loadData = async () => {
    try {
      const [sRes, pRes, aRes] = await Promise.all([
        fetch('/api/integrations/status'),
        fetch('/api/projects'),
        fetch('/api/waf/summary'),
      ]);
      if (sRes.ok) setStatus(await sRes.json());
      if (aRes.ok) setAutoml(await aRes.json());
      if (pRes.ok) {
        const data = await pRes.json();
        setScans(data.scans || []);
        if ((data.scans || []).length > 0 && !activeScan) {
          setActiveScan(data.scans[0]);
        }
      }
    } catch {
      // Backend not started yet
    }
  };

  useEffect(() => {
    loadData();
  }, []);

  const inspectWaf = async () => {
    const res = await fetch('/api/waf/inspect', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ method: 'GET', path: '/', query: wafInput }),
    });
    setWafResult(await res.json());
  };

  const runGitHubScan = async (e) => {
    e.preventDefault();
    setErrorMsg('');
    if (!owned || !repoName.trim()) {
      setErrorMsg('Enter owner/repo and confirm ownership first.');
      return;
    }
    setScanning(true);
    try {
      const res = await fetch('/api/scans/github', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ repo_full_name: repoName.trim(), branch, ownership_confirmed: owned }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Scan failed');
      setActiveScan(data);
      loadData();
    } catch (err) {
      setErrorMsg(err.message);
    } finally {
      setScanning(false);
    }
  };

  const runZipScan = async () => {
    setErrorMsg('');
    if (!owned || !zipFile) {
      setErrorMsg('Select a ZIP file and confirm ownership first.');
      return;
    }
    setScanning(true);
    try {
      const form = new FormData();
      form.append('file', zipFile);
      form.append('project_name', zipFile.name);
      form.append('ownership_confirmed', String(owned));
      const res = await fetch('/api/scans/upload-zip', { method: 'POST', body: form });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'ZIP scan failed');
      setActiveScan(data);
      loadData();
    } catch (err) {
      setErrorMsg(err.message);
    } finally {
      setScanning(false);
    }
  };

  const handleFixDecision = async (approved) => {
    if (!activeScan) return;
    const res = await fetch(`/api/scans/${activeScan.id}/fix`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ approved }),
    });
    if (res.ok) {
      const updated = await res.json();
      setActiveScan({ ...activeScan, fix_status: updated.fix_status });
      loadData();
    }
  };

  const generateDeployPlan = async () => {
    const res = await fetch('/api/deploy/plan', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        project_name: activeScan?.project_name || 'ChainState App',
        deploy_to_aws: true,
        description: infraDesc,
      }),
    });
    if (res.ok) setDeployPlan(await res.json());
  };

  const verifyAuditIntegrity = async () => {
    await fetch('/api/audit/anchor-merkle', { method: 'POST' });
    const res = await fetch('/api/audit/verify');
    if (res.ok) setAuditVerify(await res.json());
  };

  const retrainFromPayloadsRepo = async () => {
    setTraining(true);
    try {
      await fetch('/api/waf/train', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ clone_if_missing: true, max_per_category: 1200, repo_full_name: datasetRepo }),
      });
      await loadData();
    } finally {
      setTraining(false);
    }
  };

  const approveDeploy = async (approved) => {
    if (!deployPlan) return;
    const res = await fetch('/api/deploy/approve', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ plan_id: deployPlan.id, approved, dry_run: true }),
    });
    if (res.ok) setDeployPlan(await res.json());
  };

  const verifyAuditIntegrity = async () => {
    await fetch('/api/audit/anchor-merkle', { method: 'POST' });
    const res = await fetch('/api/audit/verify');
    if (res.ok) setAuditVerify(await res.json());
  };

  const retrainFromPayloadsRepo = async () => {
    setTraining(true);
    try {
      await fetch('/api/waf/train', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ clone_if_missing: true, max_per_category: 1200, repo_full_name: datasetRepo }),
      });
      await loadData();
    } finally {
      setTraining(false);
    }
  };

  return (
    <div style={{ maxWidth: 1100, margin: '0 auto', padding: 28 }}>
      <header style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 24 }}>
        <div>
          <h1 style={{ margin: 0 }}>ChainState Portal</h1>
          <p style={{ margin: '4px 0 0', color: '#94a3b8' }}>
            Code Security Scanner, Report Generator &amp; ML WAF
          </p>
        </div>
        <a
          href="/api/waf/report"
          target="_blank"
          rel="noreferrer"
          style={{ background: '#2563eb', color: '#fff', padding: '10px 16px', borderRadius: 8, textDecoration: 'none', fontWeight: 600 }}
        >
          AutoML Justification Report
        </a>
      </header>

      <section style={cardStyle}>
        <h2 style={{ marginTop: 0 }}>Integration Status</h2>
        {!status ? (
          <p style={{ color: '#94a3b8' }}>Start FastAPI backend on port 8000 to view live status.</p>
        ) : (
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(170px, 1fr))', gap: 12 }}>
            {['github', 'supabase', 'gemini', 'aws'].map((key) => (
              <div key={key} style={{ background: '#0f172a', padding: 12, borderRadius: 8, border: '1px solid #1e293b' }}>
                <strong style={{ textTransform: 'uppercase' }}>{key}</strong>
                <div style={{ marginTop: 6, color: status[key]?.connected ? '#4ade80' : '#facc15' }}>
                  {status[key]?.connected ? 'Connected' : status[key]?.configured ? 'Configured' : 'Not Configured'}
                </div>
              </div>
            ))}
            <div style={{ background: '#0f172a', padding: 12, borderRadius: 8, border: '1px solid #1e293b' }}>
              <strong>WAF MODEL</strong>
              <div style={{ marginTop: 6, color: status.waf_model_ready ? '#4ade80' : '#f87171' }}>
                {status.waf_model_ready ? 'Trained (PayloadsAllTheThings)' : 'Not Trained'}
              </div>
            </div>
          </div>
        )}
      </section>

      <section style={cardStyle}>
        <h2 style={{ marginTop: 0 }}>AutoML Model Comparison &amp; Graphs (PayloadsAllTheThings)</h2>
        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginBottom: 14, alignItems: 'center' }}>
          <input
            value={datasetRepo}
            onChange={(e) => setDatasetRepo(e.target.value)}
            placeholder="owner/PayloadsAllTheThings"
            style={{ ...inputStyle, flex: 1, minWidth: 240 }}
          />
          <button onClick={retrainFromPayloadsRepo} disabled={training} style={{ background: '#2563eb', color: '#fff', border: 0, padding: '10px 16px', borderRadius: 6, cursor: 'pointer', fontWeight: 600 }}>
            {training ? 'Training All Models...' : 'Sync Repo & Retrain AutoML'}
          </button>
          <span style={{ fontSize: 12, color: '#94a3b8' }}>
            Webhook URL: <code>/api/webhooks/github/dataset</code>
          </span>
        </div>

        {automl ? (
          <>
            <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginBottom: 14 }}>
              {[
                { key: 'supervised', label: `Supervised (Best: ${automl.winner_supervised})`, list: automl.supervised_results },
                { key: 'unsupervised', label: `Unsupervised (Best: ${automl.winner_unsupervised})`, list: automl.unsupervised_results },
                { key: 'semi_supervised', label: `Semi-Supervised (Best: ${automl.winner_semi_supervised})`, list: automl.semi_supervised_results },
              ].map((t) => (
                <button
                  key={t.key}
                  onClick={() => setActiveTab(t.key)}
                  style={{
                    padding: '8px 14px',
                    borderRadius: 6,
                    border: '1px solid #334155',
                    cursor: 'pointer',
                    background: activeTab === t.key ? '#2563eb' : '#0f172a',
                    color: '#fff',
                    fontWeight: 600,
                  }}
                >
                  {t.label}
                </button>
              ))}
            </div>

            {(() => {
              const rows =
                activeTab === 'supervised'
                  ? automl.supervised_results
                  : activeTab === 'unsupervised'
                  ? automl.unsupervised_results
                  : automl.semi_supervised_results || [];
              return (
                <div>
                  <div style={{ background: '#0f172a', padding: 14, borderRadius: 8, marginBottom: 14 }}>
                    <div style={{ fontSize: 13, color: '#94a3b8', marginBottom: 10 }}>
                      Weighted Score Graph (0.35 Recall + 0.25 F1 + 0.15 Precision + 0.15 (1-FPR) + 0.10 Latency) — {automl.dataset_rows} rows
                    </div>
                    {rows.map((r) => (
                      <div key={r.name} style={{ marginBottom: 8 }}>
                        <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 13, marginBottom: 3 }}>
                          <span>
                            <strong>{r.name}</strong> {r.verdict === 'Selected' ? '⭐ BEST' : `(${r.verdict})`}
                          </span>
                          <span>Score: {r.final_score} | Recall: {r.recall} | FPR: {r.fpr}</span>
                        </div>
                        <div style={{ background: '#1e293b', height: 12, borderRadius: 6, overflow: 'hidden' }}>
                          <div
                            style={{
                              width: `${Math.round((r.final_score || 0) * 100)}%`,
                              height: '100%',
                              background: r.verdict === 'Selected' ? '#22c55e' : r.verdict === 'Runner-up' ? '#3b82f6' : '#64748b',
                            }}
                          />
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              );
            })()}
          </>
        ) : (
          <p style={{ color: '#94a3b8' }}>No AutoML summary loaded yet. Click "Sync Repo &amp; Retrain AutoML".</p>
        )}
      </section>

      <section style={cardStyle}>
        <h2 style={{ marginTop: 0 }}>Scan Code (GitHub Repo or ZIP Upload)</h2>
        <label style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 12, fontSize: 14 }}>
          <input type="checkbox" checked={owned} onChange={(e) => setOwned(e.target.checked)} />
          I confirm I own or am authorized to scan this application
        </label>
        <form onSubmit={runGitHubScan} style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginBottom: 12 }}>
          <input
            value={repoName}
            onChange={(e) => setRepoName(e.target.value)}
            placeholder="owner/repo (e.g. gundatejeswararao7/Chainstate)"
            style={{ ...inputStyle, flex: 1, minWidth: 260 }}
          />
          <input
            value={branch}
            onChange={(e) => setBranch(e.target.value)}
            placeholder="branch"
            style={{ ...inputStyle, width: 110 }}
          />
          <button type="submit" disabled={scanning} style={{ background: '#16a34a', color: '#fff', border: 0, padding: '10px 16px', borderRadius: 6, cursor: 'pointer', fontWeight: 600 }}>
            {scanning ? 'Scanning...' : 'Scan GitHub Repo'}
          </button>
        </form>
        <div style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
          <input type="file" accept=".zip" onChange={(e) => setZipFile(e.target.files?.[0] || null)} />
          <button onClick={runZipScan} disabled={scanning} style={{ background: '#0ea5e9', color: '#fff', border: 0, padding: '10px 16px', borderRadius: 6, cursor: 'pointer', fontWeight: 600 }}>
            Scan Uploaded ZIP
          </button>
        </div>
        {errorMsg && <p style={{ color: '#f87171', marginTop: 10 }}>{errorMsg}</p>}
      </section>

      {activeScan && (
        <section style={cardStyle}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10 }}>
            <h2 style={{ margin: 0 }}>
              Scan Report: {activeScan.project_name} ({activeScan.findings_count} findings)
            </h2>
            <a
              href={activeScan.report_url}
              target="_blank"
              rel="noreferrer"
              style={{ background: '#334155', color: '#fff', padding: '8px 14px', borderRadius: 6, textDecoration: 'none', fontSize: 14 }}
            >
              Open Full HTML Report
            </a>
          </div>
          {activeScan.findings_count > 0 && (
            <>
              <div style={{ overflowX: 'auto', marginTop: 12 }}>
                <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
                  <thead>
                    <tr style={{ background: '#0f172a', textAlign: 'left' }}>
                      <th style={{ padding: 8 }}>File : Line</th>
                      <th style={{ padding: 8 }}>Issue</th>
                      <th style={{ padding: 8 }}>Why Dangerous</th>
                      <th style={{ padding: 8 }}>Severity</th>
                      <th style={{ padding: 8 }}>ML Conf</th>
                      <th style={{ padding: 8 }}>Suggested Fix</th>
                    </tr>
                  </thead>
                  <tbody>
                    {activeScan.findings.map((f, i) => (
                      <tr key={i} style={{ borderTop: '1px solid #1f2937' }}>
                        <td style={{ padding: 8 }}><code>{f.file_path}:{f.line_number}</code></td>
                        <td style={{ padding: 8 }}><strong>{f.issue}</strong></td>
                        <td style={{ padding: 8 }}>{f.reason}</td>
                        <td style={{ padding: 8, textTransform: 'uppercase' }}>{f.severity}</td>
                        <td style={{ padding: 8 }}>{f.ml_confidence}</td>
                        <td style={{ padding: 8 }}>{f.suggested_fix}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div style={{ marginTop: 14, display: 'flex', gap: 10, alignItems: 'center' }}>
                <strong>Close these backdoors and fix these issues?</strong>
                <button onClick={() => handleFixDecision(true)} style={{ background: '#16a34a', color: '#fff', border: 0, padding: '8px 14px', borderRadius: 6, cursor: 'pointer' }}>
                  Yes, Approve Fixes
                </button>
                <button onClick={() => handleFixDecision(false)} style={{ background: '#475569', color: '#fff', border: 0, padding: '8px 14px', borderRadius: 6, cursor: 'pointer' }}>
                  No, Report Only
                </button>
                <span style={{ color: '#94a3b8', fontSize: 13 }}>Status: {activeScan.fix_status}</span>
              </div>
            </>
          )}
        </section>
      )}

      <section style={cardStyle}>
        <h2 style={{ marginTop: 0 }}>AWS Deployment Assistant (Optional per Project)</h2>
        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
          <input
            value={infraDesc}
            onChange={(e) => setInfraDesc(e.target.value)}
            placeholder="Describe infrastructure or leave blank for AI auto-design..."
            style={{ ...inputStyle, flex: 1, minWidth: 260 }}
          />
          <button onClick={generateDeployPlan} style={{ background: '#7c3aed', color: '#fff', border: 0, padding: '10px 16px', borderRadius: 6, cursor: 'pointer', fontWeight: 600 }}>
            Generate AWS Plan + Terraform
          </button>
          <a href="/api/deploy/cloudformation" target="_blank" rel="noreferrer" style={{ color: '#93c5fd', alignSelf: 'center', fontSize: 13 }}>
            IAM Role CloudFormation YAML
          </a>
        </div>
        {deployPlan && (
          <div style={{ marginTop: 14, background: '#0f172a', padding: 14, borderRadius: 8 }}>
            <div>
              <strong>Status:</strong> {deployPlan.status} | <strong>Est. Cost:</strong> ${deployPlan.estimated_monthly_usd}/mo
            </div>
            <ul style={{ marginTop: 8 }}>
              {(deployPlan.resources || []).map((r, idx) => (
                <li key={idx}><code>{r.type}</code> — {r.name} (${r.monthly_usd}/mo)</li>
              ))}
            </ul>
            <div style={{ display: 'flex', gap: 10, marginTop: 10 }}>
              <button onClick={() => approveDeploy(true)} style={{ background: '#16a34a', color: '#fff', border: 0, padding: '8px 14px', borderRadius: 6, cursor: 'pointer' }}>
                Approve &amp; Deploy (Dry-Run)
              </button>
              <button onClick={() => approveDeploy(false)} style={{ background: '#475569', color: '#fff', border: 0, padding: '8px 14px', borderRadius: 6, cursor: 'pointer' }}>
                Reject Plan
              </button>
            </div>
          </div>
        )}
      </section>

      <section style={cardStyle}>
        <h2 style={{ marginTop: 0 }}>Blockchain Audit Trail (SHA-256 + Merkle Root)</h2>
        <button onClick={verifyAuditIntegrity} style={{ background: '#0d9488', color: '#fff', border: 0, padding: '10px 16px', borderRadius: 6, cursor: 'pointer', fontWeight: 600 }}>
          Anchor Merkle Root &amp; Verify Integrity
        </button>
        {auditVerify && (
          <pre style={{ marginTop: 12, background: '#0f172a', padding: 12, borderRadius: 6, overflowX: 'auto' }}>
            {JSON.stringify(auditVerify, null, 2)}
          </pre>
        )}
      </section>

      <section style={cardStyle}>
        <h2 style={{ marginTop: 0 }}>ML WAF Live Inspector</h2>
        <div style={{ display: 'flex', gap: 10 }}>
          <input
            value={wafInput}
            onChange={(e) => setWafInput(e.target.value)}
            style={{ ...inputStyle, flex: 1 }}
          />
          <button onClick={inspectWaf} style={{ background: '#2563eb', color: '#fff', border: 0, padding: '10px 16px', borderRadius: 6, cursor: 'pointer', fontWeight: 600 }}>
            Inspect Request
          </button>
        </div>
        {wafResult && (
          <pre style={{ marginTop: 12, background: '#0f172a', padding: 12, borderRadius: 6, overflowX: 'auto' }}>
            {JSON.stringify(wafResult, null, 2)}
          </pre>
        )}
      </section>

      {scans.length > 0 && (
        <section style={cardStyle}>
          <h2 style={{ marginTop: 0 }}>Recent Scans</h2>
          <ul style={{ paddingLeft: 18, margin: 0 }}>
            {scans.slice(0, 8).map((s) => (
              <li key={s.id} style={{ marginBottom: 6 }}>
                <button onClick={() => setActiveScan(s)} style={{ background: 'none', border: 0, color: '#60a5fa', cursor: 'pointer', padding: 0 }}>
                  {s.project_name}
                </button>
                {' '}— {s.findings_count} findings ({s.trigger_type})
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
