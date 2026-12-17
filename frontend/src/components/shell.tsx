"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { useAuth } from "@/lib/auth";

const adminItems = [
  ["/dashboard", "Overview", "▦"], ["/network", "Water network", "⌖"], ["/optimization", "Optimization centre", "◉"],
  ["/crops", "Crop demand & coefficients", "⌂"], ["/requests", "Reallocation requests", "▤"], ["/notifications", "Notifications", "◍"], ["/interbasin", "Basin transfer review", "⇄"], ["/monitoring", "Groundwater & sensors", "⌁"], ["/reports", "Reports", "↧"],
  ["/assistant", "Water assistant", "◌"], ["/users", "Users & audit", "♧"],
];
const farmerItems = [["/dashboard", "My water", "▦"], ["/network", "Village network", "⌖"], ["/crops", "Crop water demand", "⌂"], ["/requests", "My requests", "▤"], ["/notifications", "Notifications", "◍"], ["/reports", "My reports", "↧"], ["/assistant", "Water assistant", "◌"]];

export function Shell({ children }: { children: React.ReactNode }) {
  const { user, loading, logout } = useAuth();
  const pathname = usePathname();
  const [menuOpen, setMenuOpen] = useState(false);
  useEffect(() => { setMenuOpen(false); }, [pathname]);
  if (loading) return <div className="screen-loading">Loading Q-WATER AP…</div>;
  if (!user) return <>{children}</>;
  const items = user.role === "admin" ? adminItems : farmerItems;
  const footerItems = items.filter(([href]) => ["/network", "/reports"].includes(href));
  const supportEmail = process.env.NEXT_PUBLIC_SUPPORT_EMAIL;
  const supportPhone = process.env.NEXT_PUBLIC_SUPPORT_PHONE;
  return <div className="app-shell">
    <aside className={`sidebar${menuOpen ? " menu-open" : ""}`}>
      <div className="sidebar-header">
        <Link className="brand" href="/dashboard" aria-label="Q-WATER AP home"><span className="brand-mark">Q</span><span>Q-WATER <small>ANDHRA PRADESH</small></span></Link>
        <button className="mobile-menu-toggle" type="button" aria-expanded={menuOpen} aria-controls="primary-navigation" onClick={() => setMenuOpen(open => !open)}>
          <span aria-hidden="true">{menuOpen ? "×" : "☰"}</span><span>{menuOpen ? "Close" : "Menu"}</span>
        </button>
      </div>
      <div className="nav-label">{user.role === "admin" ? "WATER OPERATIONS" : "FARMER SERVICES"}</div>
      <nav id="primary-navigation" aria-label="Primary navigation">{items.map(([href, label, icon]) => <Link key={href} href={href} aria-current={pathname === href ? "page" : undefined} className={`nav-link ${pathname === href ? "active" : ""}`} onClick={() => setMenuOpen(false)}><span className="nav-icon" aria-hidden="true">{icon}</span>{label}</Link>)}</nav>
      <div className="sidebar-foot"><span className="online-dot" /> Demo workspace <small>Illustrative data</small></div>
    </aside>
    <div className="main-column">
      <header className="topbar"><Link className="mobile-brand" href="/dashboard" aria-label="Q-WATER AP home">Q-WATER AP</Link><div className="topbar-spacer" /><span className="role-pill">{user.role === "admin" ? "Administrator" : "Farmer account"}</span><div className="user-box"><span className="avatar">{user.email.slice(0, 1).toUpperCase()}</span><a className="user-email" href={`mailto:${user.email}`}>{user.email}</a></div><button className="quiet-button" type="button" onClick={logout}>Sign out</button></header>
      <main className="page-content">{children}</main>
      <footer className="app-footer">
        <span className="copyright">© {new Date().getFullYear()} Q-WATER AP · Decision support only</span>
        <nav className="footer-links" aria-label="Footer navigation">{footerItems.map(([href, label]) => <Link key={href} href={href}>{label}</Link>)}</nav>
        <div className="footer-contact">
          {supportEmail && <a href={`mailto:${supportEmail}`}>Email support</a>}
          {supportPhone && <a href={`tel:${supportPhone.replace(/[^\d+]/g, "")}`}>Call {supportPhone}</a>}
          <span>Demonstration data · not operational guidance</span>
        </div>
      </footer>
    </div>
  </div>;
}
