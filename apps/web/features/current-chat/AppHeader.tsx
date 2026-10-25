export function AppHeader({ connected }: { connected: boolean }) {
  return (
    <header className="app-header">
      <a className="brand" href="/" aria-label="TestProduct home">
        <span className="brand-mark">T·P</span>
        <span><strong>TestProduct</strong><small>AI TESTCASE HARNESS</small></span>
      </a>
      <div className="header-context"><span>Current Chat</span><b>/</b><strong>Test workspace</strong></div>
      <div className={connected ? "service-pill online" : "service-pill"}><i />{connected ? "API CONNECTED" : "API OFFLINE"}</div>
    </header>
  );
}
