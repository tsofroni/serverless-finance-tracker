import { useEffect, useState } from "react";
import { ToastProvider } from "./context/ToastContext";
import Dashboard from "./components/Dashboard";
import ExpenseForm from "./components/ExpenseForm";
import IncomeForm from "./components/IncomeForm";
import SavingsGoals from "./components/SavingsGoals";
import BudgetSettings from "./components/BudgetSettings";
import { isApiConfigured, SESSION_EXPIRED_EVENT } from "./services/api";
import {
  completeLoginFromRedirect,
  getCurrentUser,
  isAuthConfigured,
  login,
  logout,
} from "./services/auth";
import styles from "./App.module.css";

const TABS = [
  { id: "dashboard", label: "📊 Dashboard" },
  { id: "expenses", label: "🧾 Expenses" },
  { id: "income", label: "💰 Income" },
  { id: "savings", label: "🏦 Savings" },
  { id: "budget", label: "⚙️ Budget" },
];

function App() {
  const [activeTab, setActiveTab] = useState("dashboard");
  const [dark, setDark] = useState(() => localStorage.getItem("dark") === "1");
  const [user, setUser] = useState(null);
  const [authChecked, setAuthChecked] = useState(false);
  const [authError, setAuthError] = useState("");

  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark);
    localStorage.setItem("dark", dark ? "1" : "0");
  }, [dark]);

  // On load: finish a sign-in redirect from Cognito, or restore a stored session.
  useEffect(() => {
    let cancelled = false;
    completeLoginFromRedirect()
      .catch((err) => !cancelled && setAuthError(err.message))
      .finally(() => {
        if (cancelled) return;
        setUser(getCurrentUser());
        setAuthChecked(true);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  // The API layer fires this when a request comes back 401 or the token expired.
  useEffect(() => {
    const onExpired = () => {
      setUser(null);
      setAuthError("Your session has expired. Please sign in again.");
    };
    window.addEventListener(SESSION_EXPIRED_EVENT, onExpired);
    return () => window.removeEventListener(SESSION_EXPIRED_EVENT, onExpired);
  }, []);

  const renderTab = () => {
    switch (activeTab) {
      case "dashboard": return <Dashboard />;
      case "expenses": return <ExpenseForm />;
      case "income": return <IncomeForm />;
      case "savings": return <SavingsGoals />;
      case "budget": return <BudgetSettings />;
      default: return <Dashboard />;
    }
  };

  const renderSignIn = () => (
    <main className={styles.main}>
      <section className={styles.signIn}>
        <h2>Welcome to Finance Tracker</h2>
        <p>
          Track income and expenses, set category budgets and save towards goals.
          Sign in or create a free account to get started. Your data is private to your account.
        </p>
        {authError && <p className={styles.authError}>{authError}</p>}
        <button className={styles.signInButton} onClick={login} disabled={!isAuthConfigured()}>
          Sign in / Sign up
        </button>
      </section>
    </main>
  );

  return (
    <ToastProvider>
      <div className={styles.app}>
        <header className={styles.header}>
          <h1>Finance Tracker</h1>
          <div className={styles.headerActions}>
            {user && <span className={styles.userEmail}>{user.email}</span>}
            {user && (
              <button className={styles.darkToggle} onClick={logout}>
                Sign out
              </button>
            )}
            <button className={styles.darkToggle} onClick={() => setDark((d) => !d)}>
              {dark ? "☀️ Light" : "🌙 Dark"}
            </button>
          </div>
        </header>
        {!isAuthConfigured() && (
          <div className={styles.apiWarning}>
            Cognito is not configured (VITE_COGNITO_DOMAIN, VITE_COGNITO_CLIENT_ID, VITE_COGNITO_REDIRECT_URI) — sign-in is unavailable.
          </div>
        )}
        {!isApiConfigured() && (
          <div className={styles.apiWarning}>
            VITE_API_URL is not set — API calls will fail. Rebuild the frontend with your API Gateway URL.
          </div>
        )}
        {!authChecked ? null : user ? (
          <>
            <nav className={styles.nav}>
              <div className={styles.tabs}>
                {TABS.map((tab) => (
                  <button
                    key={tab.id}
                    className={activeTab === tab.id ? styles.tabActive : styles.tab}
                    onClick={() => setActiveTab(tab.id)}
                  >
                    {tab.label}
                  </button>
                ))}
              </div>
            </nav>
            <main className={styles.main}>{renderTab()}</main>
          </>
        ) : (
          renderSignIn()
        )}
      </div>
    </ToastProvider>
  );
}

export default App;
