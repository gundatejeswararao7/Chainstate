import React, { useEffect, useState } from 'react';

const cardStyle = {
  background: '#111827',
  border: '1px solid #1f2937',
  borderRadius: '10px',
  padding: '18px',
  marginBottom: '18px',
};

export default function App() {
  const [status, setStatus] = useState(null);
  const [projects, setProjects] = useState([]);
  const [wafInput, setWafInput] = useState("GET /users?id=1' OR 1=1 --");
  const [wafResult, setWafResult] = useState(null);
  const [repoName, setRepoName] = useState('');
  const [owned, setOwned] = useState(false);

  const loadData = async () => {
    try {
      const [sRes, pRes] = await Promise.all([
        fetch('/api/integrations/status'),
        fetch('/api/projects'),
      ]);
      if (sRes.ok) setStatus(await sRes.json());
      if (pRes.ok) {
        const data = await pRes.json();
        setProjects(data.projects || []);
      }
    } catch {
      // Backend might not be running yet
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

  const connectRepo = async (e) => {
    e.preventDefault();
    if (!owned || !repoName.trim()) return;
    await fetch('/api/projects/connect', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        name: repoName.split('/').pop(),
        source_type: 'github',
        repo_full_name: repoName.trim(),
        ownership_confirmed: owned,
      }),
    });
    setRepoName('');
    loadData();
  };

  return (
    <div style={{ maxWidth: 1000, margin: '0 auto', padding: 28 }}>
      <header style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 24 }}>
        <div>
          <h1 style={{ margin: 0 }}>ChainState Portal</h1>
          <p style={{ margin: '4px 0 0', color: '#94a3b8' }}>
            AI Security Scanner, ML WAF &amp; AWS Deployment Middleware
          </p>
        </div>
        <a
          href="/api/waf/report"
          target="_blank"
          rel="noreferrer"
          style={{ background: '#2563eb', color: '#fff', padding: '10px 16px', borderRadius: 8, textDecoration: 'none', fontWeight: 600 }}
        >
          View AutoML Justification Report
        </a>
      </header>

      <section style={cardStyle}>
        <h2 style={{ marginTop: 0 }}>Integration Status</h2>
        {!status ? (
          <p style={{ color: '#94a3b8' }}>Start FastAPI backend on port 8000 to load live status.</p>
        ) : (
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(170px, 1fr))', gap: 12 }}>
            {['github', 'supabase', 'gemini', 'aws'].map((key) => (
              <div key={key} style={{ background: '#0f172a', padding: 12, borderRadius: 8, border: '1px solid #1e293b' }}>
                <strong style={{ textTransform: 'uppercase' }}>{key}</strong>
                <div style={{ marginTop: 6, color: status[key]?.connected ? '#4ade80' : '#facc15' }}>
                  {status[key]?.connected ? 'Connected' : status[key]?.configured ? 'Configured (Check)' : 'Not Configured'}
                </div>
              </div>
            ))}
            <div style={{ background: '#0f172a', padding: 12, borderRadius: 8, border: '1px solid #1e293b' }}>
              <strong>WAF MODEL</strong>
              <div style={{ marginTop: 6, color: status.waf_model_ready ? '#4ade80' : '#f87171' }}>
                {status.waf_model_ready ? 'Ready' : 'Not Trained'}
              </div>
            </div>
          </div>
        )}
      </section>

      <section style={cardStyle}>
        <h2 style={{ marginTop: 0 }}>Connect GitHub Repository</h2>
        <form onSubmit={connectRepo} style={{ display: 'flex', gap: 10, flexWrap: 'wrap', alignItems: 'center' }}>
          <input
            value={repoName}
            onChange={(e) => setRepoName(e.target.value)}
            placeholder="owner/repo (e.g. gundatejeswararao7/Chainstate)"
            style={{ flex: 1, minWidth: 260, padding: 10, borderRadius: 6, border: '1px solid #334155', background: '#0f172a', color: '#fff' }}
          />
          <label style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 14 }}>
            <input type="checkbox" checked={owned} onChange={(e) => setOwned(e.target.checked)} />
            I confirm ownership / authorization to scan
          </label>
          <button type="submit" style={{ background: '#16a34a', color: '#fff', border: 0, padding: '10px 16px', borderRadius: 6, cursor: 'pointer', fontWeight: 600 }}>
            Connect
          </button>
        </form>
        {projects.length > 0 && (
          <ul style={{ marginTop: 14, paddingLeft: 18 }}>
            {projects.map((p) => (
              <li key={p.id}>
                <strong>{p.name}</strong> ({p.repo_full_name || p.source_type}) — <em>{p.status}</em>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section style={cardStyle}>
        <h2 style={{ marginTop: 0 }}>ML WAF Live Inspector</h2>
        <div style={{ display: 'flex', gap: 10 }}>
          <input
            value={wafInput}
            onChange={(e) => setWafInput(e.target.value)}
            style={{ flex: 1, padding: 10, borderRadius: 6, border: '1px solid #334155', background: '#0f172a', color: '#fff' }}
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
    </div>
  );
}
