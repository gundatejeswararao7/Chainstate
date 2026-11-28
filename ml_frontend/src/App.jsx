import React, { useEffect, useState } from 'react';

export default function App() {
  const [tab, setTab] = useState('overview');
  const [status, setStatus] = useState(null);
  const [automl, setAutoml] = useState(null);
  const [allModels, setAllModels] = useState(null);
  const [activePool, setActivePool] = useState('supervised');
  const [datasetRepo, setDatasetRepo] = useState('swisskyrepo/PayloadsAllTheThings');
  const [training, setTraining] = useState(false);
  const [wafInput, setWafInput] = useState('');
  const [wafResult, setWafResult] = useState(null);

  const loadData = async () => {
    try {
      const [sRes, aRes, mRes] = await Promise.all([
        fetch('/api/integrations/status'),
        fetch('/api/waf/summary'),
        fetch('/api/waf/all-models'),
      ]);
      if (sRes.ok) setStatus(await sRes.json());
      if (aRes.ok) setAutoml(await aRes.json());
      if (mRes.ok) setAllModels(await mRes.json());
    } catch {
      // Backend not started yet
    }
  };

  useEffect(() => {
    loadData();
  }, []);

  const retrainFromRepo = async () => {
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

  const inspectWaf = async () => {
    if (!wafInput.trim()) return;
    const res = await fetch('/api/waf/inspect', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ method: 'GET', path: '/', query: wafInput }),
    });
    setWafResult(await res.json());
  };

  const modelRows =
    !automl
      ? []
      : activePool === 'supervised'
      ? automl.supervised_results
      : activePool === 'unsupervised'
      ? automl.unsupervised_results
      : automl.semi_supervised_results || [];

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
              <h1 style={{ margin: 0, fontSize: 28, fontWeight: 800 }}>ChainState ML Studio</h1>
              <p style={{ margin: '4px 0 0', color: '#94a3b8', fontSize: 14 }}>
                Overview · GitHub Dataset Training · AutoML Graphs · Live WAF
              </p>
            </div>
          </div>
          <a href="/api/waf/all-models-report" target="_blank" rel="noreferrer" className="btn btn-primary" style={{ textDecoration: 'none' }}>
            All Models Output Report (HTML)
          </a>
        </header>

        <nav className="nav-pills">
          <button onClick={() => setTab('overview')} className={`nav-pill ${tab === 'overview' ? 'active' : ''}`}>
            1. Overview &amp; AI Models
          </button>
          <button onClick={() => setTab('waf')} className={`nav-pill ${tab === 'waf' ? 'active' : ''}`}>
            2. Live WAF Inspector
          </button>
        </nav>

        {tab === 'overview' && (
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
              <h2 style={{ marginTop: 0 }}>Train Models from GitHub Dataset Repo</h2>
              <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginBottom: 16 }}>
                <input
                  value={datasetRepo}
                  onChange={(e) => setDatasetRepo(e.target.value)}
                  placeholder="owner/dataset-repo"
                  className="input-field"
                  style={{ flex: 1, minWidth: 240 }}
                />
                <button onClick={retrainFromRepo} disabled={training} className="btn btn-primary">
                  {training ? 'Training All 14 Models...' : 'Sync Repo & Train Models'}
                </button>
              </div>

              {automl && (
                <>
                  <div style={{ background: 'rgba(22,163,74,0.12)', border: '1px solid rgba(34,197,94,0.35)', padding: 16, borderRadius: 12, marginBottom: 16 }}>
                    <div style={{ fontSize: 12, color: '#4ade80', fontWeight: 700 }}>RECOMMENDED BEST MODEL</div>
                    <div style={{ fontSize: 18, fontWeight: 800, marginTop: 4 }}>
                      Supervised → {automl.winner_supervised} + Unsupervised → {automl.winner_unsupervised} (Zero-Day)
                    </div>
                    <p style={{ margin: '6px 0 0', fontSize: 13, color: '#cbd5e1' }}>
                      Trained on {automl.dataset_rows} rows ({automl.attack_rows} attack / {automl.benign_rows} benign).{' '}
                      {automl.winner_supervised} achieved {automl.supervised_results?.[0]?.recall} Recall and {automl.supervised_results?.[0]?.fpr} FPR.
                    </p>
                  </div>

                  <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginBottom: 16 }}>
                    {[
                      { key: 'supervised', label: `Supervised (${automl.winner_supervised})` },
                      { key: 'unsupervised', label: `Unsupervised (${automl.winner_unsupervised})` },
                      { key: 'semi_supervised', label: `Semi-Supervised (${automl.winner_semi_supervised})` },
                    ].map((p) => (
                      <button
                        key={p.key}
                        onClick={() => setActivePool(p.key)}
                        className={`nav-pill ${activePool === p.key ? 'active' : ''}`}
                      >
                        {p.label}
                      </button>
                    ))}
                  </div>

                  <div style={{ background: 'rgba(15,23,42,0.75)', padding: 16, borderRadius: 12 }}>
                    {modelRows.map((r) => (
                      <div key={r.name} style={{ marginBottom: 11 }}>
                        <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 13, marginBottom: 4 }}>
                          <span><strong>{r.name}</strong> {r.verdict === 'Selected' ? '⭐ BEST' : `(${r.verdict})`}</span>
                          <span>Score: {r.final_score} | Recall: {r.recall} | FPR: {r.fpr}</span>
                        </div>
                        <div className="bar-track">
                          <div
                            className="bar-fill"
                            style={{
                              width: `${Math.round((r.final_score || 0) * 100)}%`,
                              background: r.verdict === 'Selected' ? '#22c55e' : r.verdict === 'Runner-up' ? '#3b82f6' : '#64748b',
                            }}
                          />
                        </div>
                      </div>
                    ))}
                  </div>
                </>
              )}
            </section>

            {allModels && (
              <section className="glass-card">
                <h2 style={{ marginTop: 0 }}>All ChainState ML Modules (WAF, AWS Infra, Scanner, Cloud Drift)</h2>
                {(allModels.sections || []).map((sec) => (
                  <div key={sec.id} style={{ background: 'rgba(15,23,42,0.75)', padding: 16, borderRadius: 12, marginBottom: 14 }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', marginBottom: 10 }}>
                      <strong>{sec.title}</strong>
                      <span style={{ color: '#4ade80', fontWeight: 700 }}>Best: {sec.winner}</span>
                    </div>
                    {sec.results.map((r) => (
                      <div key={r.name} style={{ marginBottom: 8 }}>
                        <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 12, marginBottom: 3 }}>
                          <span>{r.name} ({r.learning_type}) {r.verdict === 'Selected' ? '⭐' : ''}</span>
                          <span>Score: {r.final_score} | Acc: {r.accuracy} | F1: {r.f1}</span>
                        </div>
                        <div className="bar-track">
                          <div
                            className="bar-fill"
                            style={{
                              width: `${Math.round((r.final_score || 0) * 100)}%`,
                              background: r.verdict === 'Selected' ? '#22c55e' : r.verdict === 'Runner-up' ? '#3b82f6' : '#64748b',
                            }}
                          />
                        </div>
                      </div>
                    ))}
                  </div>
                ))}
              </section>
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
              <pre style={{ marginTop: 12, background: 'rgba(15,23,42,0.85)', padding: 14, borderRadius: 10, overflowX: 'auto' }}>
                {JSON.stringify(wafResult, null, 2)}
              </pre>
            )}
          </section>
        )}
      </div>
    </>
  );
}
