import React, { useEffect, useState } from 'react';

export default function App() {
  const [section, setSection] = useState('scanner');
  const [projects, setProjects] = useState([]);
  const [scans, setScans] = useState([]);
  const [activeScan, setActiveScan] = useState(null);

  const [repoName, setRepoName] = useState('');
  const [branch, setBranch] = useState('main');
  const [owned, setOwned] = useState(false);
  const [zipFile, setZipFile] = useState(null);
  const [scanning, setScanning] = useState(false);
  const [errorMsg, setErrorMsg] = useState('');

  const [monitorRepo, setMonitorRepo] = useState('');
  const [auditVerify, setAuditVerify] = useState(null);

  const [selectedDeployRepo, setSelectedDeployRepo] = useState('');
  const [deploySourceType, setDeploySourceType] = useState('monitored_repo');
  const [deployLinkOrZip, setDeployLinkOrZip] = useState('');
  const [existingCloudSetup, setExistingCloudSetup] = useState(false);
  const [existingResourceId, setExistingResourceId] = useState('');
  const [infraDesc, setInfraDesc] = useState('');
  const [deployPlan, setDeployPlan] = useState(null);
  const [deployModeTab, setDeployModeTab] = useState('terraform');
  const [activeModelInfo, setActiveModelInfo] = useState(null);

  const loadData = async () => {
    try {
      const [pRes, aRes] = await Promise.all([
        fetch('/api/projects'),
        fetch('/api/waf/summary'),
      ]);
      if (aRes.ok) setActiveModelInfo(await aRes.json());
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

  const generateDeployPlan = async () => {
    const targetRepo =
      deploySourceType === 'monitored_repo' ? selectedDeployRepo : deployLinkOrZip.trim();
    const res = await fetch('/api/deploy/plan', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        project_name: targetRepo ? targetRepo.split('/').pop().replace('.zip', '') : (activeScan?.project_name || 'ChainState App'),
        source_type: deploySourceType,
        repo_full_name: targetRepo || null,
        deploy_to_aws: true,
        existing_cloud_setup: existingCloudSetup,
        existing_resource_id: existingResourceId.trim(),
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

  return (
    <>
      <div className="bg-scene" />
      <div className="bg-grid" />
      <div className="container">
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
                Code Scanner · Chain Monitoring · AWS Cloud Deploy
              </p>
              {activeModelInfo && (
                <div style={{ marginTop: 6, fontSize: 12, color: '#4ade80', fontWeight: 600 }}>
                  ● Connected to AutoML Studio Model: {activeModelInfo.winner_model || activeModelInfo.winner_supervised} ({activeModelInfo.source_repo} · Supabase Cloud)
                </div>
              )}
            </div>
          </div>
          <a
            href="http://localhost:5174"
            target="_blank"
            rel="noreferrer"
            className="btn btn-muted"
            style={{ textDecoration: 'none' }}
          >
            Open ML Studio (Port 5174)
          </a>
        </header>

        <nav className="nav-pills">
          {[
            { id: 'scanner', label: '1. Code Scanner & Reports' },
            { id: 'monitoring', label: '2. Chain Monitoring' },
            { id: 'deploy', label: '3. Cloud Deploy (AWS)' },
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

        {/* TAB 1: CODE SCANNER & REPORTS */}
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
          </>
        )}

        {/* TAB 2: CHAIN MONITORING + MERKLE AUDIT */}
        {section === 'monitoring' && (
          <>
            <section className="glass-card">
              <h2 style={{ marginTop: 0 }}>ChainState Continuous Monitoring (Push-Triggered)</h2>
              <p style={{ color: '#94a3b8', fontSize: 14, marginTop: 0 }}>
                Enroll GitHub repositories here. Every push/commit webhook scans the pushed files using the connected ML models and generates a report for that project.
              </p>
              <form onSubmit={enrollMonitoring} style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
                <input
                  value={monitorRepo}
                  onChange={(e) => setMonitorRepo(e.target.value)}
                  placeholder="owner/repo to monitor on every push"
                  className="input-field"
                  style={{ flex: 1, minWidth: 260 }}
                />
                <button type="submit" className="btn btn-primary">Add to ChainState Monitoring</button>
              </form>
              {projects.length > 0 && (
                <ul style={{ paddingLeft: 18, marginTop: 14, marginBottom: 0 }}>
                  {projects.map((p) => (
                    <li key={p.id} style={{ marginBottom: 6 }}>
                      <strong>{p.repo_full_name || p.name}</strong> — {p.monitoring_enabled ? '● Monitoring Active' : p.status}
                    </li>
                  ))}
                </ul>
              )}
            </section>

            <section className="glass-card">
              <h2 style={{ marginTop: 0 }}>Commit-Triggered Scan Reports</h2>
              {scans.length === 0 ? (
                <p style={{ color: '#94a3b8' }}>No scans yet. Push to a monitored repo or run a scan in Tab 1.</p>
              ) : (
                <ul style={{ paddingLeft: 18, margin: 0 }}>
                  {scans.map((s) => (
                    <li key={s.id} style={{ marginBottom: 8 }}>
                      <strong>{s.project_name}</strong> ({s.trigger_type}{s.commit_sha ? ` · ${s.commit_sha.slice(0, 7)}` : ''}) — {s.findings_count} findings{' '}
                      <a href={s.report_url} target="_blank" rel="noreferrer" style={{ color: '#60a5fa' }}>Open Report</a>
                    </li>
                  ))}
                </ul>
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

        {/* TAB 3: CLOUD DEPLOY (AWS + TERRAFORM) */}
        {section === 'deploy' && (
          <section className="glass-card">
            <h2 style={{ marginTop: 0 }}>Describe &amp; Deploy to AWS</h2>
            <p style={{ color: '#94a3b8', fontSize: 14, marginTop: 0 }}>
              Choose a monitored repo, GitHub link, or ZIP project. Describe your setup (or leave blank for AI design), audit the generated Terraform with ML, or update an existing cloud setup.
            </p>

            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 12 }}>
              {[
                { id: 'monitored_repo', label: 'Monitored / Connected Repo' },
                { id: 'github_link', label: 'Paste GitHub Link' },
                { id: 'zip_upload', label: 'Uploaded ZIP Project' },
              ].map((s) => (
                <button
                  key={s.id}
                  onClick={() => setDeploySourceType(s.id)}
                  className={`nav-pill ${deploySourceType === s.id ? 'active' : ''}`}
                >
                  {s.label}
                </button>
              ))}
            </div>

            <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginBottom: 12 }}>
              {deploySourceType === 'monitored_repo' ? (
                <select
                  value={selectedDeployRepo}
                  onChange={(e) => setSelectedDeployRepo(e.target.value)}
                  className="input-field"
                  style={{ minWidth: 250 }}
                >
                  <option value="">-- Select Monitored / Scanned Repo --</option>
                  {projects.map((p) => (
                    <option key={p.id} value={p.repo_full_name || p.name}>
                      {p.repo_full_name || p.name}
                    </option>
                  ))}
                </select>
              ) : deploySourceType === 'github_link' ? (
                <input
                  value={deployLinkOrZip}
                  onChange={(e) => setDeployLinkOrZip(e.target.value)}
                  placeholder="https://github.com/owner/repo"
                  className="input-field"
                  style={{ minWidth: 260 }}
                />
              ) : (
                <input
                  type="file"
                  accept=".zip"
                  onChange={(e) => setDeployLinkOrZip(e.target.files?.[0]?.name || '')}
                  style={{ alignSelf: 'center' }}
                />
              )}

              <input
                value={infraDesc}
                onChange={(e) => setInfraDesc(e.target.value)}
                placeholder="Describe infrastructure or leave blank for AI auto-design"
                className="input-field"
                style={{ flex: 1, minWidth: 260 }}
              />
            </div>

            <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', alignItems: 'center', marginBottom: 14 }}>
              <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 14 }}>
                <input
                  type="checkbox"
                  checked={existingCloudSetup}
                  onChange={(e) => setExistingCloudSetup(e.target.checked)}
                />
                Application is already set up in AWS (Update existing instead of creating new VPC)
              </label>
              {existingCloudSetup && (
                <input
                  value={existingResourceId}
                  onChange={(e) => setExistingResourceId(e.target.value)}
                  placeholder="Existing VPC / Resource ID (e.g. vpc-0abc123)"
                  className="input-field"
                  style={{ minWidth: 240 }}
                />
              )}
            </div>

            <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', alignItems: 'center' }}>
              <button onClick={generateDeployPlan} className="btn btn-primary">
                Generate Plan + Audit Terraform
              </button>
              <a href="/api/deploy/cloudformation" target="_blank" rel="noreferrer" style={{ color: '#93c5fd', fontSize: 13 }}>
                IAM Role CloudFormation YAML
              </a>
            </div>
            {deployPlan && (
              <div style={{ marginTop: 16, background: 'rgba(15,23,42,0.8)', padding: 16, borderRadius: 12 }}>
                <div style={{ marginBottom: 10 }}>
                  <strong>Mode:</strong> {deployPlan.mode} | <strong>Status:</strong> {deployPlan.status} | <strong>Region:</strong> {deployPlan.region} | <strong>Est. Cost:</strong> ${deployPlan.estimated_monthly_usd}/mo
                </div>
                {deployPlan.terraform_audit && (
                  <div style={{ marginBottom: 12, padding: 10, borderRadius: 8, background: deployPlan.terraform_audit.issues_count === 0 ? 'rgba(22,163,74,0.12)' : 'rgba(234,179,8,0.12)', border: '1px solid rgba(148,163,184,0.2)' }}>
                    <strong>Terraform ML Security Audit ({deployPlan.terraform_audit.ml_model_used}):</strong>{' '}
                    Syntax {deployPlan.terraform_audit.valid_syntax ? 'Valid' : 'Error'} ·{' '}
                    {deployPlan.terraform_audit.issues_count} misconfigurations ·{' '}
                    ML Risk Score: {deployPlan.terraform_audit.ml_misconfig_probability}
                  </div>
                )}
                <div style={{ display: 'flex', gap: 8, marginBottom: 12 }}>
                  <button onClick={() => setDeployModeTab('terraform')} className={`nav-pill ${deployModeTab === 'terraform' ? 'active' : ''}`}>Terraform Code (.tf)</button>
                  <button onClick={() => setDeployModeTab('console')} className={`nav-pill ${deployModeTab === 'console' ? 'active' : ''}`}>AWS Console Step-by-Step</button>
                  <button onClick={() => setDeployModeTab('resources')} className={`nav-pill ${deployModeTab === 'resources' ? 'active' : ''}`}>Resources ({(deployPlan.resources || []).length})</button>
                </div>

                {deployModeTab === 'terraform' && (
                  <pre style={{ background: '#020617', padding: 12, borderRadius: 8, overflowX: 'auto', fontSize: 12 }}>{deployPlan.terraform_hcl}</pre>
                )}
                {deployModeTab === 'console' && (
                  <ol style={{ margin: 0, paddingLeft: 20, lineHeight: 1.7, fontSize: 13 }}>
                    {(deployPlan.aws_console_steps || []).map((step, i) => <li key={i}>{step}</li>)}
                  </ol>
                )}
                {deployModeTab === 'resources' && (
                  <ul style={{ margin: 0 }}>
                    {(deployPlan.resources || []).map((r, idx) => <li key={idx}><code>{r.type}</code> — {r.name} (${r.monthly_usd}/mo)</li>)}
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
      </div>
    </>
  );
}
