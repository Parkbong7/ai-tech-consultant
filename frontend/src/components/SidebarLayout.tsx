import { useState, type ReactNode } from "react";
import { NavLink, useLocation } from "react-router-dom";

interface NavItem {
  to: string;
  label: string;
  badge?: string;
}

const NAV_ITEMS: NavItem[] = [
  { to: "/", label: "Dashboard" },
  { to: "/knowledge", label: "Knowledge Brain" },
  { to: "/inbox", label: "Inbox Agent", badge: "Stage 2" },
  { to: "/scope", label: "Meeting-to-Scope", badge: "Stage 2" },
  { to: "/follow-up", label: "Follow-up Analysis", badge: "Stage 3" },
  { to: "/evaluations", label: "Evaluations", badge: "Stage 3" },
];

const PAGE_TITLES: Record<string, string> = {
  "/": "Operations Dashboard",
  "/knowledge": "Knowledge Brain Q&A",
  "/inbox": "Inbox Agent",
  "/scope": "Meeting-to-Scope",
  "/follow-up": "Follow-up Scope Analysis",
  "/evaluations": "Evaluations & Benchmarks",
};

interface SidebarLayoutProps {
  children: ReactNode;
}

export function SidebarLayout({ children }: SidebarLayoutProps) {
  const [mobileOpen, setMobileOpen] = useState(false);
  const location = useLocation();
  const activeTitle = PAGE_TITLES[location.pathname] ?? "AI Tech Consultant";

  return (
    <div className="app-shell">
      <aside className={`sidebar ${mobileOpen ? "open" : ""}`}>
        <div className="brand">
          <div className="brand-mark">AC</div>
          <div>
            <div className="brand-title">AI Tech Consultant</div>
            <div className="brand-sub">Engineering Control Plane</div>
          </div>
        </div>

        <div>
          <div className="nav-section-label">Workspace</div>
          <nav className="nav-list" aria-label="Main Navigation">
            {NAV_ITEMS.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.to === "/"}
                onClick={() => setMobileOpen(false)}
                className={({ isActive }) => `nav-link ${isActive ? "active" : ""}`}
              >
                <span>{item.label}</span>
                {item.badge && <span className="nav-stage-pill">{item.badge}</span>}
              </NavLink>
            ))}
          </nav>
        </div>

        <div className="sidebar-footer">
          <strong>Human-in-the-Loop</strong>
          <div>All drafts and client proposals enforce mandatory human sign-off.</div>
        </div>
      </aside>

      <div className="main-viewport">
        <header className="topbar">
          <div style={{ display: "flex", alignItems: "center", gap: "0.75rem" }}>
            <button
              type="button"
              className="mobile-nav-toggle"
              onClick={() => setMobileOpen((prev) => !prev)}
            >
              {mobileOpen ? "Close" : "Menu"}
            </button>
            <span className="topbar-title">{activeTitle}</span>
          </div>
          <span className="badge badge-violet">Brilliant Directories Domain</span>
        </header>

        <main className="content-container">{children}</main>
      </div>
    </div>
  );
}
