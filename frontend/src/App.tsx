import { AgentDrawer, EndingModal, EventBanner, Splash, Toasts } from "./components/Overlays";
import { TopNav } from "./components/Widgets";
import { useStore } from "./state/store";
import { AnalyticsView, Dashboard, LedgerView, MarketView, Residents } from "./views/Views";

export default function App() {
  const { view, error, clearError } = useStore();
  return (
    <div className={`app view-${view}`}>
      <TopNav />
      {error && (
        <div className="error-bar" role="alert">
          <span>{error}</span>
          <button onClick={clearError} aria-label="Dismiss">×</button>
        </div>
      )}
      <EventBanner />
      <main key={view} className="view-enter">
        {view === "dashboard" && <Dashboard />}
        {view === "residents" && <Residents />}
        {view === "ledger" && <LedgerView />}
        {view === "market" && <MarketView />}
        {view === "analytics" && <AnalyticsView />}
      </main>
      <Toasts />
      <AgentDrawer />
      <EndingModal />
      <Splash />
    </div>
  );
}
