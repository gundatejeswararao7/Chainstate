import React, { useEffect, useState } from 'react';

export default function App() {
  const [section, setSection] = useState('overview');
  const [status, setStatus] = useState(null);
  const [projects, setProjects] = useState([]);
  const [scans, setScans] = useState([]);
  const [activeScan, setActiveScan] = useState(null);
  const [wafInput, setWafInput] = useState('');
  const [wafResult, setWafResult] = useState(null);

  const [repoName, setRepoName] = useState('');
  const [branch, setBranch] = useState('main');
  const [owned, setOwned] = useState(false);
  const [zipFile, setZipFile] = useState(null);
  const [scanning, setScanning] = useState(false);
  const [errorMsg, setErrorMsg] = useState('');

  const [infraDesc, setInfraDesc] = useState('');
  const [selectedDeployRepo, setSelectedDeployRepo] = useState('');
  const [deployPlan, setDeployPlan] = useState(null);
  const [deployModeTab, setDeployModeTab] = useState('terraform');
  const [monitorRepo, setMonitorRepo] = useState('');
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
        setProjects(data.projects || []);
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
    if (!repoName.trim()) {
      setErrorMsg('Please enter a GitHub repository (owner/repo).');
      return;
    }
    if (!owned) {
      setErrorMsg('Please check the ownership confirmation box above.');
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
    if (!zipFile) {
      setErrorMsg('Please select a ZIP file.');
      return;
    }
    if (!owned) {
      setErrorMsg('Please check the ownership confirmation box above.');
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
        project_name: selectedDeployRepo ? selectedDeployRepo.split('/').pop() : (activeScan?.project_name || 'ChainState App'),
        repo_full_name: selectedDeployRepo || null,
        deploy_to_aws: true,
        description: infraDesc,
      }),
    });
    if (res.ok) setDeployPlan(await res.json());
  };

  const approveDeploy = async (approved, dryRun = true) => {
    if (!deployPlan) return;
    const res = await fetch('/api/deploy/approve', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ plan_id: deployPlan.id, approved, dry_run: dryRun }),
    });
    if (res.ok) setDeployPlan(await res.json());
  };

  const enrollMonitoring = async (e) => {
    e.preventDefault();
    if (!monitorRepo.trim()) return;
    await fetch('/api/monitoring/enroll', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ repo_full_name: monitorRepo.trim(), enabled: true }),
    });
    setMonitorRepo('');
    loadData();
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

  const modelRows =
    !automl
      ? []
      : activeTab === 'supervised'
      ? automl.supervised_results
      : activeTab === 'unsupervised'
      ? automl.unsupervised_results
      : automl.semi_supervised_results || [];

  return (
    <>
      <div className="bg-scene" />
      <div className="bg-grid" />
      <div className="container">
        {/* 3D Animated Hero Header */}
        <header className="hero-wrap">
          <div style={{ display: 'flex', alignItems: 'center', gap: 20 }}>
            <div className="cube-stage" aria-hidden="true">
              <div className="cube-3d">
                <div className="cube-face face-front" />
                <div className="cube-face face-back" />
                <div className="cube-face face-right" />
                <div className="cube-face face-left" />
                <div className="cube-face face-top" />
                <div className="cube-face face-bottom" />
              </div>
            </div>
            <div>
              <h1 style={{ margin: 0, fontSize: 30, fontWeight: 800, letterSpacing: '-0.02em' }}>
                ChainState
              </h1>
              <p style={{ margin: '4px 0 0', color: '#94a3b8', fontSize: 14 }}>
                AI Code Scanner · AutoML WAF · AWS Infrastructure · Merkle Audit
              </p>
            </div>
          </div>
          <a
            href="/api/waf/report"
            target="_blank"
            rel="noreferrer"
            className="btn btn-primary"
            style={{ textDecoration: 'none' }}
          >
            AutoML Justification Report
          </a>
        </header>

        {/* Simple, Understandable Section Tabs */}
        <nav className="nav-pills">
          {[
            { id: 'overview', label: '1. Overview & AI Models' },
            { id: 'scanner', label: '2. Code Scanner & Reports' },
            { id: 'monitoring', label: '3. ChainState Monitoring' },
            { id: 'deploy', label: '4. Cloud Deploy (AWS)' },
            { id: 'waf_audit', label: '5. Live WAF & Blockchain Audit' },
          ].map((tab) => (
            <button
              key={tab.id}
              onClick={() => setSection(tab.id)}
              className={`nav-pill ${section === tab.id ? 'active' : ''}`}
            >
              {tab.label}
            </button>
          ))}
        </nav>

        {/* TAB 1: OVERVIEW & AUTOML GRAPHS */}
        {section === 'overview' && (
          <>
            <section className="glass-card">
              <h2 style={{ marginTop: 0 }}>Connected Services</h2>
              {!status ? (
                <p style={{ color: '#94a3b8' }}>Start FastAPI backend on port 8000 to view live status.</p>
              ) : (
                <div className="status-grid">
                  {['github', 'supabase', 'gemini', 'aws'].map((key) => (
                    <div key={key} className="status-tile">
                      <strong style={{ textTransform: 'uppercase', fontSize: 12, color: '#94a3b8' }}>{key}</strong>
                      <div style={{ marginTop: 6, fontSize: 15, fontWeight: 700, color: status[key]?.connected ? '#4ade80' : '#facc15' }}>
                        {status[key]?.connected ? '● Connected' : status[key]?.configured ? '● Configured' : '○ Not Configured'}
                      </div>
                    </div>
                  ))}
                  <div className="status-tile">
                    <strong style={{ fontSize: 12, color: '#94a3b8' }}>WAF MODEL</strong>
                    <div style={{ marginTop: 6, fontSize: 15, fontWeight: 700, color: status.waf_model_ready ? '#4ade80' : '#f87171' }}>
                      {status.waf_model_ready ? '● Trained & Ready' : '○ Not Trained'}
                    </div>
                  </div>
                </div>
              )}
            </section>

            <section className="glass-card">
              <h2 style={{ marginTop: 0 }}>AutoML Model Comparison &amp; Graphs</h2>
              <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginBottom: 16, alignItems: 'center' }}>
                <input
                  value={datasetRepo}
                  onChange={(e) => setDatasetRepo(e.target.value)}
                  placeholder="owner/PayloadsAllTheThings"
                  className="input-field"
                  style={{ flex: 1, minWidth: 240 }}
                />
                <button onClick={retrainFromPayloadsRepo} disabled={training} className="btn btn-primary">
                  {training ? 'Training All 14 Models...' : 'Sync Repo & Retrain'}
                </button>
              </div>

              {automl ? (
                <>
                  <div style={{ background: 'rgba(22, 163, 74, 0.12)', border: '1px solid rgba(34, 197, 94, 0.35)', padding: 16, borderRadius: 12, marginBottom: 16 }}>
                    <div style={{ fontSize: 13, color: '#4ade80', fontWeight: 700, textTransform: 'uppercase' }}>
                      Recommended Learning Type &amp; Best Model
                    </div>
                    <div style={{ fontSize: 18, fontWeight: 800, marginTop: 4 }}>
                      Supervised → {automl.winner_supervised} (Primary) + Unsupervised → {automl.winner_unsupervised} (Zero-Day Layer)
                    </div>
                    <p style={{ margin: '6px 0 0', fontSize: 13, color: '#cbd5e1', lineHeight: 1.5 }}>
                      <strong>Why Supervised is better here:</strong> This dataset has {automl.dataset_rows} labeled samples ({automl.attack_rows} attack + {automl.benign_rows} benign).{' '}
                      <strong>{automl.winner_supervised}</strong> achieves{' '}
                      <strong>{automl.supervised_results?.[0]?.recall}</strong> Recall with{' '}
                      <strong>{automl.supervised_results?.[0]?.fpr}</strong> False Positive Rate at{' '}
                      <strong>{automl.supervised_results?.[0]?.latency_ms} ms</strong>/req, whereas the best Unsupervised model (<strong>{automl.winner_unsupervised}</strong>) has{' '}
                      <strong>{automl.unsupervised_results?.[0]?.fpr}</strong> FPR.
                    </p>
                  </div>

                  <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginBottom: 16 }}>
                    {[
                      { key: 'supervised', label: `Supervised (Best: ${automl.winner_supervised})` },
                      { key: 'unsupervised', label: `Unsupervised (Best: ${automl.winner_unsupervised})` },
                      { key: 'semi_supervised', label: `Semi-Supervised (Best: ${automl.winner_semi_supervised})` },
                    ].map((t) => (
                      <button
                        key={t.key}
                        onClick={() => setActiveTab(t.key)}
                        className={`nav-pill ${activeTab === t.key ? 'active' : ''}`}
                      >
                        {t.label}
                      </button>
                    ))}
                  </div>

                  <div style={{ background: 'rgba(15,23,42,0.75)', padding: 16, borderRadius: 12 }}>
                    <div style={{ fontSize: 13, color: '#94a3b8', marginBottom: 12 }}>
                      Dataset: {automl.dataset_rows} rows ({automl.attack_rows} attack / {automl.benign_rows} benign)
                    </div>
                    {modelRows.map((r) => (
                      <div key={r.name} style={{ marginBottom: 11 }}>
                        <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 13, marginBottom: 4 }}>
                          <span>
                            <strong>{r.name}</strong> {r.verdict === 'Selected' ? '⭐ BEST' : `(${r.verdict})`}
                          </span>
                          <span>Score: {r.final_score} | Recall: {r.recall} | FPR: {r.fpr}</span>
                        </div>
                        <div className="bar-track">
                          <div
                            className="bar-fill"
                            style={{
                              width: `${Math.round((r.final_score || 0) * 100)}%`,
                              background:
                                r.verdict === 'Selected'
                                  ? 'linear-gradient(90deg,#22c55e,#10b981)'
                                  : r.verdict === 'Runner-up'
                                  ? 'linear-gradient(90deg,#3b82f6,#6366f1)'
                                  : '#64748b',
                            }}
                          />
                        </div>
                      </div>
                    ))}
                  </div>
                </>
              ) : (
                <p style={{ color: '#94a3b8' }}>Loading AutoML summary...</p>
              )}
            </section>
          </>
        )}

        {/* TAB 2: CODE SCANNER & REPORTS */}
        {section === 'scanner' && (
          <>
            <section className="glass-card">
              <h2 style={{ marginTop: 0 }}>Scan Application (GitHub Repo or ZIP)</h2>
              <label style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 14, fontSize: 14 }}>
                <input type="checkbox" checked={owned} onChange={(e) => setOwned(e.target.checked)} />
                I confirm I own or am authorized to scan this application
              </label>
              <form onSubmit={runGitHubScan} style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginBottom: 12 }}>
                <input
                  value={repoName}
                  onChange={(e) => setRepoName(e.target.value)}
                  placeholder="owner/repo"
                  className="input-field"
                  style={{ flex: 1, minWidth: 260 }}
                />
                <input
                  value={branch}
                  onChange={(e) => setBranch(e.target.value)}
                  placeholder="branch"
                  className="input-field"
                  style={{ width: 110 }}
                />
                <button type="submit" disabled={scanning} className="btn btn-success">
                  {scanning ? 'Scanning...' : 'Scan GitHub Repo'}
                </button>
              </form>
              <div style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
                <input type="file" accept=".zip" onChange={(e) => setZipFile(e.target.files?.[0] || null)} />
                <button onClick={runZipScan} disabled={scanning} className="btn btn-info">
                  Scan Uploaded ZIP
                </button>
              </div>
              {errorMsg && <p style={{ color: '#f87171', marginTop: 10 }}>{errorMsg}</p>}
            </section>

            {activeScan && (
              <section className="glass-card">
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10 }}>
                  <h2 style={{ margin: 0 }}>
                    {activeScan.project_name} — {activeScan.findings_count} Findings
                  </h2>
                  <a href={activeScan.report_url} target="_blank" rel="noreferrer" className="btn btn-muted" style={{ textDecoration: 'none' }}>
                    Open Full HTML Report
                  </a>
                </div>
                {activeScan.findings_count > 0 && (
                  <>
                    <div style={{ overflowX: 'auto', marginTop: 14 }}>
                      <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
                        <thead>
                          <tr style={{ background: 'rgba(15,23,42,0.85)', textAlign: 'left' }}>
                            <th style={{ padding: 10 }}>File : Line</th>
                            <th style={{ padding: 10 }}>Issue</th>
                            <th style={{ padding: 10 }}>Why Dangerous</th>
                            <th style={{ padding: 10 }}>Severity</th>
                            <th style={{ padding: 10 }}>AI Risk</th>
                            <th style={{ padding: 10 }}>Suggested Fix</th>
                          </tr>
                        </thead>
                        <tbody>
                          {activeScan.findings.map((f, i) => (
                            <tr key={i} style={{ borderTop: '1px solid rgba(148,163,184,0.12)' }}>
                              <td style={{ padding: 10 }}><code>{f.file_path}:{f.line_number}</code></td>
                              <td style={{ padding: 10 }}><strong>{f.issue}</strong></td>
                              <td style={{ padding: 10 }}>{f.reason}</td>
                              <td style={{ padding: 10, textTransform: 'uppercase' }}>{f.severity}</td>
                              <td style={{ padding: 10 }}>{f.ml_confidence}</td>
                              <td style={{ padding: 10 }}>{f.suggested_fix}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                    <div style={{ marginTop: 16, display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
                      <strong>Close these backdoors and fix these issues?</strong>
                      <button onClick={() => handleFixDecision(true)} className="btn btn-success">Yes, Approve Fixes</button>
                      <button onClick={() => handleFixDecision(false)} className="btn btn-muted">No, Report Only</button>
                      <span style={{ color: '#94a3b8', fontSize: 13 }}>Status: {activeScan.fix_status}</span>
                    </div>
                  </>
                )}
              </section>
            )}

            {scans.length > 0 && (
              <section className="glass-card">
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
          </>
        )}

        {/* TAB 3: CHAINSTATE MONITORING */}
        {section === 'monitoring' && (
          <>
            <section className="glass-card">
              <h2 style={{ marginTop: 0 }}>ChainState Continuous Monitoring (Push-Triggered)</h2>
              <p style={{ color: '#94a3b8', fontSize: 14, marginTop: 0 }}>
                Enroll GitHub repositories here. Every push/commit webhook automatically scans the pushed files and generates a report for that project.
              </p>
              <form onSubmit={enrollMonitoring} style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
                <input
                  value={monitorRepo}
                  onChange={(e) => setMonitorRepo(e.target.value)}
                  placeholder="owner/repo to monitor on every push"
                  className="input-field"
                  style={{ flex: 1, minWidth: 260 }}
                />
                <button type="submit" className="btn btn-primary">
                  Add to ChainState Monitoring
                </button>
              </form>
              {projects.length > 0 && (
                <div style={{ marginTop: 16 }}>
                  <h3 style={{ marginBottom: 8 }}>Monitored Repositories</h3>
                  <ul style={{ paddingLeft: 18, margin: 0 }}>
                    {projects.map((p) => (
                      <li key={p.id} style={{ marginBottom: 6 }}>
                        <strong>{p.repo_full_name || p.name}</strong> — <span>{p.monitoring_enabled ? '● Monitoring Active' : p.status}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </section>

            <section className="glass-card">
              <h2 style={{ marginTop: 0 }}>Commit-Triggered Scan Reports</h2>
              {scans.length === 0 ? (
                <p style={{ color: '#94a3b8' }}>No commit scans yet. Push to a monitored repo with your GitHub webhook active.</p>
              ) : (
                <ul style={{ paddingLeft: 18, margin: 0 }}>
                  {scans.map((s) => (
                    <li key={s.id} style={{ marginBottom: 8 }}>
                      <strong>{s.project_name}</strong> ({s.trigger_type}{s.commit_sha ? ` · ${s.commit_sha.slice(0, 7)}` : ''}) — {s.findings_count} findings{' '}
                      <a href={s.report_url} target="_blank" rel="noreferrer" style={{ color: '#60a5fa' }}>
                        Open Report
                      </a>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </>
        )}

        {/* TAB 4: AWS DEPLOYMENT ASSISTANT */}
        {section === 'deploy' && (
          <section className="glass-card">
            <h2 style={{ marginTop: 0 }}>Describe &amp; Deploy to AWS</h2>
            <p style={{ color: '#94a3b8', fontSize: 14, marginTop: 0 }}>
              Select a monitored/connected GitHub repo, then get Terraform code, step-by-step AWS Console instructions, or deploy directly with your AWS credentials.
            </p>
            <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginBottom: 12 }}>
              <select
                value={selectedDeployRepo}
                onChange={(e) => setSelectedDeployRepo(e.target.value)}
                className="input-field"
                style={{ minWidth: 250 }}
              >
                <option value="">-- Select GitHub / Monitored Repo (Optional) --</option>
                {projects.map((p) => (
                  <option key={p.id} value={p.repo_full_name || p.name}>
                    {p.repo_full_name || p.name}
                  </option>
                ))}
              </select>
              <input
                value={infraDesc}
                onChange={(e) => setInfraDesc(e.target.value)}
                placeholder="Describe infrastructure or leave blank for AI auto-design"
                className="input-field"
                style={{ flex: 1, minWidth: 260 }}
              />
              <button onClick={generateDeployPlan} className="btn btn-primary">
                Generate Plan + Terraform + Console Steps
              </button>
              <a href="/api/deploy/cloudformation" target="_blank" rel="noreferrer" style={{ color: '#93c5fd', alignSelf: 'center', fontSize: 13 }}>
                IAM Role CloudFormation YAML
              </a>
            </div>
            {deployPlan && (
              <div style={{ marginTop: 16, background: 'rgba(15,23,42,0.8)', padding: 16, borderRadius: 12 }}>
                <div style={{ marginBottom: 10 }}>
                  <strong>Status:</strong> {deployPlan.status} | <strong>Region:</strong> {deployPlan.region} | <strong>Est. Cost:</strong> ${deployPlan.estimated_monthly_usd}/mo
                </div>
                <div style={{ display: 'flex', gap: 8, marginBottom: 12 }}>
                  <button onClick={() => setDeployModeTab('terraform')} className={`nav-pill ${deployModeTab === 'terraform' ? 'active' : ''}`}>
                    Terraform Code (.tf)
                  </button>
                  <button onClick={() => setDeployModeTab('console')} className={`nav-pill ${deployModeTab === 'console' ? 'active' : ''}`}>
                    AWS Console Step-by-Step
                  </button>
                  <button onClick={() => setDeployModeTab('resources')} className={`nav-pill ${deployModeTab === 'resources' ? 'active' : ''}`}>
                    Resources ({(deployPlan.resources || []).length})
                  </button>
                </div>

                {deployModeTab === 'terraform' && (
                  <pre style={{ background: '#020617', padding: 12, borderRadius: 8, overflowX: 'auto', fontSize: 12 }}>
                    {deployPlan.terraform_hcl}
                  </pre>
                )}
                {deployModeTab === 'console' && (
                  <ol style={{ margin: 0, paddingLeft: 20, lineHeight: 1.7, fontSize: 13 }}>
                    {(deployPlan.aws_console_steps || []).map((step, i) => (
                      <li key={i}>{step}</li>
                    ))}
                  </ol>
                )}
                {deployModeTab === 'resources' && (
                  <ul style={{ margin: 0 }}>
                    {(deployPlan.resources || []).map((r, idx) => (
                      <li key={idx}><code>{r.type}</code> — {r.name} (${r.monthly_usd}/mo)</li>
                    ))}
                  </ul>
                )}

                {deployPlan.connection_report && (
                  <pre style={{ marginTop: 12, background: '#020617', padding: 12, borderRadius: 8, overflowX: 'auto', fontSize: 12 }}>
                    {JSON.stringify(deployPlan.connection_report, null, 2)}
                  </pre>
                )}

                <div style={{ display: 'flex', gap: 10, marginTop: 14, flexWrap: 'wrap' }}>
                  <button onClick={() => approveDeploy(true, true)} className="btn btn-info">Approve &amp; Dry-Run</button>
                  <button onClick={() => approveDeploy(true, false)} className="btn btn-success">Approve &amp; Create Live in AWS</button>
                  <button onClick={() => approveDeploy(false, true)} className="btn btn-muted">Reject Plan</button>
                </div>
              </div>
            )}
          </section>
        )}

        {/* TAB 4: LIVE WAF & MERKLE BLOCKCHAIN AUDIT */}
        {section === 'waf_audit' && (
          <>
            <section className="glass-card">
              <h2 style={{ marginTop: 0 }}>ML WAF Live Request Inspector</h2>
              <div style={{ display: 'flex', gap: 10 }}>
                <input
                  value={wafInput}
                  onChange={(e) => setWafInput(e.target.value)}
                  placeholder="Enter HTTP request or payload to inspect..."
                  className="input-field"
                  style={{ flex: 1 }}
                />
                <button onClick={inspectWaf} className="btn btn-primary">Inspect Request</button>
              </div>
              {wafResult && (
                <pre style={{ marginTop: 12, background: 'rgba(15,23,42,0.85)', padding: 14, borderRadius: 10, overflowX: 'auto' }}>
                  {JSON.stringify(wafResult, null, 2)}
                </pre>
              )}
            </section>

            <section className="glass-card">
              <h2 style={{ marginTop: 0 }}>Blockchain Audit Trail (SHA-256 + Merkle Root)</h2>
              <button onClick={verifyAuditIntegrity} className="btn btn-info">
                Anchor Merkle Root &amp; Verify Integrity
              </button>
              {auditVerify && (
                <pre style={{ marginTop: 12, background: 'rgba(15,23,42,0.85)', padding: 14, borderRadius: 10, overflowX: 'auto' }}>
                  {JSON.stringify(auditVerify, null, 2)}
                </pre>
              )}
            </section>
          </>
        )}
      </div>
    </>
  );
}
