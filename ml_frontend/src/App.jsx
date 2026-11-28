import React, { useEffect, useState } from 'react';

function VerticalBarChart({ candidates }) {
  if (!candidates || candidates.length === 0) return null;
  const width = 760;
  const height = 260;
  const padLeft = 44;
  const padBottom = 64;
  const chartW = width - padLeft - 20;
  const chartH = height - padBottom - 20;
  const barW = Math.min(54, Math.floor(chartW / candidates.length) - 16);
  const step = chartW / candidates.length;

  return (
    <div style={{ overflowX: 'auto' }}>
      <svg viewBox={`0 0 ${width} ${height}`} style={{ width: '100%', maxWidth: 780, display: 'block', margin: '0 auto' }}>
        {[0, 0.25, 0.5, 0.75, 1.0].map((tick) => {
          const y = 20 + chartH * (1 - tick);
          return (
            <g key={tick}>
              <line x1={padLeft} y1={y} x2={width - 16} y2={y} stroke="rgba(148,163,184,0.16)" />
              <text x={padLeft - 8} y={y + 4} fill="#94a3b8" fontSize="11" textAnchor="end">
                {tick.toFixed(2)}
              </text>
            </g>
          );
        })}

        {candidates.map((c, idx) => {
          const score = Math.max(0, Math.min(1, c.final_score || 0));
          const bh = Math.max(4, score * chartH);
          const x = padLeft + idx * step + (step - barW) / 2;
          const y = 20 + chartH - bh;
          const fill =
            c.verdict === 'Selected'
              ? '#22c55e'
              : c.verdict === 'Runner-up'
              ? '#3b82f6'
              : '#64748b';
          const shortName = c.name.length > 14 ? `${c.name.slice(0, 12)}…` : c.name;

          return (
            <g key={c.name}>
              <rect x={x} y={y} width={barW} height={bh} rx="6" fill={fill} />
              <text x={x + barW / 2} y={y - 6} fill="#f8fafc" fontSize="11" fontWeight="700" textAnchor="middle">
                {score.toFixed(3)}
              </text>
              <text
                x={x + barW / 2}
                y={20 + chartH + 18}
                fill={c.verdict === 'Selected' ? '#4ade80' : '#cbd5e1'}
                fontSize="11"
                fontWeight={c.verdict === 'Selected' ? '700' : '500'}
                textAnchor="middle"
              >
                {shortName}
              </text>
              <text x={x + barW / 2} y={20 + chartH + 34} fill="#94a3b8" fontSize="10" textAnchor="middle">
                {c.verdict === 'Selected' ? 'BEST' : c.verdict}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}

export default function App() {
  const [tab, setTab] = useState('train');
  const [status, setStatus] = useState(null);
  const [history, setHistory] = useState([]);
  const [selectedIdx, setSelectedIdx] = useState(0);
  const [lookupRepo, setLookupRepo] = useState('');
  const [lookupMsg, setLookupMsg] = useState('');
  const [datasetRepo, setDatasetRepo] = useState('');
  const [training, setTraining] = useState(false);
  const [polling, setPolling] = useState(false);
  const [trainMsg, setTrainMsg] = useState('');
  const [wafInput, setWafInput] = useState('');
  const [wafResult, setWafResult] = useState(null);

  const loadData = async () => {
    try {
      const [sRes, hRes] = await Promise.all([
        fetch('/api/integrations/status'),
        fetch('/api/waf/history'),
      ]);
      if (sRes.ok) setStatus(await sRes.json());
      if (hRes.ok) {
        const hData = await hRes.json();
        setHistory(hData.runs || []);
        setSelectedIdx(0);
      }
    } catch {
      // Backend not started yet
    }
  };

  const automl = history[selectedIdx] || null;

  useEffect(() => {
    loadData();
  }, []);

  const retrainFromRepo = async (e) => {
    e.preventDefault();
    if (!datasetRepo.trim()) {
      setTrainMsg('No repo added. Please enter a GitHub repo or URL.');
      return;
    }
    setTrainMsg('Scanning... streaming dataset and training models...');
    setTraining(true);
    try {
      const res = await fetch('/api/waf/train-stream', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ repo_full_name: datasetRepo.trim() }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Training failed');
      setTrainMsg(`Scanning done! Trained ${data.dataset_rows} rows via ${data.learning_mode.toUpperCase()} — Best Model: ${data.winner_model}`);
      await loadData();
    } catch (err) {
      setTrainMsg(err.message);
    } finally {
      setTraining(false);
    }
  };

  const pollUpstreamUpdates = async () => {
    const target = datasetRepo.trim();
    if (!target) {
      setTrainMsg('No repo added. Please enter a GitHub repo or URL.');
      return;
    }
    setPolling(true);
    setTrainMsg(`Scanning... checking ${target} for new commits...`);
    try {
      const res = await fetch(`/api/webhooks/datasets/poll?repo=${encodeURIComponent(target)}`, {
        method: 'POST',
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Check failed');
      setTrainMsg(
        data.should_train
          ? `Scanning done! New commit ${data.sha.slice(0, 7)} by ${data.author} — retraining in background!`
          : `Scanning done! Up to date (${data.repo} @ ${data.sha.slice(0, 7)} by ${data.author}).`
      );
    } catch (err) {
      setTrainMsg(err.message);
    } finally {
      setPolling(false);
    }
  };

  const inspectWaf = async () => {
    if (!wafInput.trim()) return;
    const res = await fetch('/api/waf/inspect', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ method: 'GET', path: '/', query: wafInput }),
    });
    setWafResult(await res.json());
  };

  const checkRepoTraining = (e) => {
    e.preventDefault();
    const q = lookupRepo.trim().toLowerCase();
    if (!q) {
      setLookupMsg('No repo added. Please enter a repo or website name.');
      return;
    }
    setLookupMsg('Scanning...');
    setTimeout(() => {
      const idx = history.findIndex((r) => (r.source_repo || '').toLowerCase().includes(q));
      if (idx >= 0) {
        const r = history[idx];
        setSelectedIdx(idx);
        setLookupMsg(
          `Scanning done! Found "${r.source_repo}": ${r.dataset_rows} rows scanned (${r.attack_rows} attack / ${r.benign_rows} benign) · ${r.learning_mode?.toUpperCase()} · Best: ${r.winner_model} (Score ${r.winner_score})`
        );
      } else {
        setLookupMsg(`Scanning done! "${lookupRepo.trim()}" has not been trained yet.`);
      }
    }, 250);
  };

  const candidates = automl?.candidates || automl?.supervised_results || [];

  return (
    <>
      <div className="bg-scene" />
      <div className="bg-grid" />
      <div className="container">
        <header className="hero-wrap">
          <div style={{ display: 'flex', alignItems: 'center', gap: 18 }}>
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
              <h1 style={{ margin: 0, fontSize: 28, fontWeight: 800 }}>ChainState ML Studio</h1>
              <p style={{ margin: '4px 0 0', color: '#94a3b8', fontSize: 14 }}>
                GitHub Stream Training · AutoML Model Selection · Live WAF
              </p>
            </div>
          </div>
          <a href="/api/waf/all-models-report" target="_blank" rel="noreferrer" className="btn btn-primary" style={{ textDecoration: 'none' }}>
            Download Full HTML Report
          </a>
        </header>

        <nav className="nav-pills">
          <button onClick={() => setTab('train')} className={`nav-pill ${tab === 'train' ? 'active' : ''}`}>
            1. Dataset Source &amp; Model Comparison
          </button>
          <button onClick={() => setTab('waf')} className={`nav-pill ${tab === 'waf' ? 'active' : ''}`}>
            2. Live WAF Inspector
          </button>
        </nav>

        {tab === 'train' && (
          <>
            <section className="glass-card">
              <h2 style={{ marginTop: 0 }}>Connect GitHub Dataset Repo (Zero-Clone Stream)</h2>
              <p style={{ color: '#94a3b8', fontSize: 14, marginTop: 0 }}>
                Streams dataset files directly through GitHub REST API using your configured <code>GITHUB_TOKEN</code>, analyzes the dataset, picks the single best learning type, and trains all candidate models.
              </p>
              <form onSubmit={retrainFromRepo} style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
                <input
                  value={datasetRepo}
                  onChange={(e) => setDatasetRepo(e.target.value)}
                  placeholder="Enter owner/repo (e.g. wiz-sec/open-cvdb or swisskyrepo/PayloadsAllTheThings)"
                  className="input-field"
                  style={{ flex: 1, minWidth: 280 }}
                />
                <button type="submit" disabled={training} className="btn btn-primary">
                  {training ? 'Scanning & Training...' : 'Stream & Train Best Model'}
                </button>
                <button type="button" onClick={pollUpstreamUpdates} disabled={polling} className="btn btn-info">
                  {polling ? 'Scanning...' : 'Check New Commits (No Webhook Needed)'}
                </button>
              </form>
              {trainMsg && <p style={{ marginTop: 10, color: '#4ade80', fontWeight: 600 }}>{trainMsg}</p>}

              {status && (
                <div className="status-grid" style={{ marginTop: 16 }}>
                  {['github', 'supabase', 'gemini', 'aws'].map((k) => (
                    <div key={k} className="status-tile">
                      <span style={{ fontSize: 11, color: '#94a3b8', textTransform: 'uppercase' }}>{k}</span>
                      <div style={{ marginTop: 4, fontWeight: 700, color: status[k]?.connected ? '#4ade80' : '#facc15' }}>
                        {status[k]?.connected ? '● Connected' : '○ Check Config'}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </section>

            {history.length > 0 && (
              <section className="glass-card">
                <h2 style={{ marginTop: 0 }}>Trained Repositories &amp; Training Progress</h2>
                <form onSubmit={checkRepoTraining} style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginBottom: 14 }}>
                  <input
                    value={lookupRepo}
                    onChange={(e) => setLookupRepo(e.target.value)}
                    placeholder="Check repo/website training status (e.g. wiz-sec/open-cvdb)"
                    className="input-field"
                    style={{ flex: 1, minWidth: 260 }}
                  />
                  <button type="submit" className="btn btn-info">Check How Much Trained</button>
                </form>
                {lookupMsg && <p style={{ margin: '0 0 14px', fontSize: 13, color: '#93c5fd', fontWeight: 600 }}>{lookupMsg}</p>}

                <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
                  {history.map((run, idx) => (
                    <button
                      key={run.source_repo + idx}
                      onClick={() => setSelectedIdx(idx)}
                      className={`nav-pill ${selectedIdx === idx ? 'active' : ''}`}
                      style={{ textAlign: 'left' }}
                    >
                      <div>{run.source_repo}</div>
                      <div style={{ fontSize: 11, opacity: 0.85, marginTop: 2 }}>
                        {run.dataset_rows} rows · {run.winner_model} (Score {run.winner_score ?? run.supervised_results?.[0]?.final_score})
                      </div>
                    </button>
                  ))}
                </div>
              </section>
            )}

            {automl && (
              <>
                <section className="glass-card">
                  <h2 style={{ marginTop: 0 }}>Data Lineage &amp; AutoML Decision</h2>
                  <div className="status-grid">
                    <div className="status-tile">
                      <span style={{ fontSize: 11, color: '#94a3b8' }}>SOURCE REPOSITORY</span>
                      <div style={{ marginTop: 6, fontWeight: 700 }}>{automl.source_repo || 'swisskyrepo/PayloadsAllTheThings'}</div>
                    </div>
                    <div className="status-tile">
                      <span style={{ fontSize: 11, color: '#94a3b8' }}>EXTRACTION API</span>
                      <div style={{ marginTop: 6, fontWeight: 700 }}>{automl.extraction_method || 'GitHub REST API (GITHUB_TOKEN)'}</div>
                    </div>
                    <div className="status-tile">
                      <span style={{ fontSize: 11, color: '#94a3b8' }}>CHOSEN LEARNING TYPE</span>
                      <div style={{ marginTop: 6, fontWeight: 700, color: '#60a5fa', textTransform: 'uppercase' }}>
                        {automl.learning_mode}
                      </div>
                    </div>
                    <div className="status-tile">
                      <span style={{ fontSize: 11, color: '#94a3b8' }}>BEST MODEL SELECTED</span>
                      <div style={{ marginTop: 6, fontWeight: 700, color: '#4ade80' }}>
                        ⭐ {automl.winner_model || automl.winner_supervised}
                      </div>
                    </div>
                  </div>
                  <p style={{ margin: '14px 0 0', fontSize: 13, color: '#cbd5e1' }}>
                    <strong>Why {automl.learning_mode} was chosen:</strong> {automl.learning_reason || `${automl.dataset_rows} labeled samples (${automl.attack_rows} attack / ${automl.benign_rows} benign).`}
                  </p>
                </section>

                <section className="glass-card">
                  <h2 style={{ marginTop: 0 }}>Model Comparison Graph ({automl.learning_mode?.toUpperCase()})</h2>
                  <VerticalBarChart candidates={candidates} />

                  <div style={{ overflowX: 'auto', marginTop: 18 }}>
                    <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
                      <thead>
                        <tr style={{ background: 'rgba(15,23,42,0.85)', textAlign: 'left' }}>
                          <th style={{ padding: 10 }}>Model</th>
                          <th style={{ padding: 10 }}>Accuracy</th>
                          <th style={{ padding: 10 }}>Precision</th>
                          <th style={{ padding: 10 }}>Recall</th>
                          <th style={{ padding: 10 }}>F1</th>
                          <th style={{ padding: 10 }}>FPR</th>
                          <th style={{ padding: 10 }}>Score</th>
                          <th style={{ padding: 10 }}>Verdict &amp; Specific Reason (Why Best / Why Rejected)</th>
                        </tr>
                      </thead>
                      <tbody>
                        {candidates.map((r) => (
                          <tr key={r.name} style={{ borderTop: '1px solid rgba(148,163,184,0.12)', background: r.verdict === 'Selected' ? 'rgba(34,197,94,0.10)' : 'transparent' }}>
                            <td style={{ padding: 10 }}><strong>{r.name}</strong></td>
                            <td style={{ padding: 10 }}>{r.accuracy}</td>
                            <td style={{ padding: 10 }}>{r.precision}</td>
                            <td style={{ padding: 10 }}>{r.recall}</td>
                            <td style={{ padding: 10 }}>{r.f1}</td>
                            <td style={{ padding: 10 }}>{r.fpr}</td>
                            <td style={{ padding: 10 }}><strong>{r.final_score}</strong></td>
                            <td style={{ padding: 10, color: r.verdict === 'Selected' ? '#4ade80' : '#cbd5e1' }}>
                              <strong>{r.verdict}</strong> — {r.reason}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </section>

                <section className="glass-card">
                  <h2 style={{ marginTop: 0 }}>
                    Scanned Dataset Rows ({automl.dataset_rows} Total — {automl.attack_rows} Attack / {automl.benign_rows} Benign)
                  </h2>
                  {automl.sample_rows && automl.sample_rows.length > 0 ? (
                    <div style={{ overflowX: 'auto' }}>
                      <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
                        <thead>
                          <tr style={{ background: 'rgba(15,23,42,0.85)', textAlign: 'left' }}>
                            <th style={{ padding: 10 }}>#</th>
                            <th style={{ padding: 10 }}>Label</th>
                            <th style={{ padding: 10 }}>Category</th>
                            <th style={{ padding: 10 }}>Source</th>
                            <th style={{ padding: 10 }}>Scanned Row Sample</th>
                          </tr>
                        </thead>
                        <tbody>
                          {automl.sample_rows.map((row, idx) => (
                            <tr key={idx} style={{ borderTop: '1px solid rgba(148,163,184,0.12)' }}>
                              <td style={{ padding: 10 }}>{idx + 1}</td>
                              <td style={{ padding: 10, color: row.label === 1 ? '#f87171' : '#4ade80', fontWeight: 700 }}>
                                {row.label === 1 ? 'Attack (1)' : 'Benign (0)'}
                              </td>
                              <td style={{ padding: 10 }}>{row.attack_type}</td>
                              <td style={{ padding: 10 }}>{row.source}</td>
                              <td style={{ padding: 10 }}><code>{row.payload}</code></td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  ) : (
                    <p style={{ color: '#94a3b8' }}>Re-run training to capture sample rows for this repository.</p>
                  )}
                </section>
              </>
            )}
          </>
        )}

        {tab === 'waf' && (
          <section className="glass-card">
            <h2 style={{ marginTop: 0 }}>Live ML WAF Request Inspector</h2>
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
              <pre style={{ marginTop: 14, background: 'rgba(15,23,42,0.85)', padding: 14, borderRadius: 10, overflowX: 'auto' }}>
                {JSON.stringify(wafResult, null, 2)}
              </pre>
            )}
          </section>
        )}
      </div>
    </>
  );
}
