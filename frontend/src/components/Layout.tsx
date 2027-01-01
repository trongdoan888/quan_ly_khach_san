import React, { useState } from 'react';
import { t, lang, switchLanguage } from '../i18n';
import { NavLink, Outlet } from 'react-router-dom';
import { useAuth } from '../contexts/AuthContext';
import { useToast } from '../contexts/ToastContext';
import { resources } from '../pages/resources';
import Bell from './Bell';
import { can } from '../services/can';

// Thin line icons (24x24 path data)
const ICONS: Record<string, string> = {
  dashboard: 'M4 4h7v7H4zM13 4h7v4h-7zM13 11h7v9h-7zM4 14h7v6H4z',
  reservations: 'M5 5h14v15H5zM5 10h14M9 3v4M15 3v4',
  'room-map': 'M9 4 3 6v14l6-2 6 2 6-2V4l-6 2-6-2zM9 4v14M15 6v14',
  rooms: 'M3 19V7M3 15h18v4M21 15v-3a3 3 0 0 0-3-3h-7v6M7 12a1.5 1.5 0 1 0 0-.1',
  availability: 'M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM20 20l-4-4',
  customers: 'M9 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7zM3 20c0-3.5 2.5-6 6-6s6 2.500 6 6M16 11a3 3 0 0 0 0-6M17 14c2.500.5 4 2.500 4 5',
  quotes: 'M4 5h16v11H9l-5 4zM8 9h8M8 12h5',
  reports: 'M4 20h16M7 17v-6M12 17V6M17 17v-9',
  blockages: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM6 6l12 12',
  conflicts: 'M12 4 3 20h18zM12 10v4M12 17h.01',
  contracts: 'M7 3h8l4 4v14H7zM15 3v4h4M10 12h6M10 16h6',
  allotments: 'M3 8l9-4 9 4-9 4zM3 8v8l9 4 9-4V8M12 12v8',
  payments: 'M3 6h18v12H3zM3 10h18M7 15h4',
  invoices: 'M6 3h12v18l-3-2-3 2-3-2-3 2zM9 8h6M9 12h6',
  commissions: 'M6 18 18 6M8 9a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM16 19a2 2 0 1 0 0-4 2 2 0 0 0 0 4z',
  pricing: 'M4 4h7l9 9-7 7-9-9zM8 8h.01',
  ota: 'M9 3v5M15 3v5M6 8h12v3a6 6 0 0 1-12 0zM12 17v4',
  'sync-logs': 'M20 11a8 8 0 0 0-14-4L4 9M4 4v5h5M4 13a8 8 0 0 0 14 4l2-2M20 20v-5h-5',
  alerts: 'M6 16v-5a6 6 0 0 1 12 0v5l2 2H4zM10 21h4',
  'audit-logs': 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 7v5l3 2',
  users: 'M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM5 21c0-4 3-6 7-6s7 2 7 6',
  help: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM9.500 9.500a2.500 2.500 0 1 1 3.500 2.300c-.700.300-1 .800-1 1.700M12 17h.01',
  logout: 'M14 4h5v16h-5M10 8l-4 4 4 4M6 12h10',
  menu: 'M4 7h16M4 12h16M4 17h16',
};

const Icon = ({ name }: { name: string }) => (
  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d={ICONS[name]} />
  </svg>
);

const GROUPS: [string, string[]][] = [
  ['Overview', ['dashboard', 'reports', 'daily-close']],
  ['Front desk', ['reservations', 'room-map', 'rooms', 'room-types', 'availability', 'blockages', 'customers', 'services']],
  ['Partners', ['quotes', 'quotations', 'contracts', 'allotments', 'conflicts']],
  ['Finance', ['payments', 'invoices', 'commissions', 'pricing']],
  ['System', ['approvals', 'alerts', 'audit-logs', 'rules', 'users', 'permissions', 'ota', 'sync-logs', 'help']],
];

// page: [label, permission module]. No module: everyone. Unknown module: admin only.
const PAGES: Record<string, [string, string?]> = {
  dashboard: ['Dashboard', 'reports'],
  reservations: ['Reservations', 'reservations'],
  'room-map': ['Room map', 'rooms'],
  rooms: ['Rooms', 'rooms'],
  availability: ['Availability', 'rooms'],
  customers: ['Customers', 'customers'],
  quotes: ['Price lookup', 'reservations'],
  reports: ['Reports', 'reports'],
  permissions: ['Permissions', 'users'],
  help: ['Help'],
  ...Object.fromEntries(resources.map((r) => [r.path, [r.title, r.module] as [string, string]])),
};

// new pages share the icon of a related one
const ALIAS: Record<string, string> = {
  'daily-close': 'reports', 'room-types': 'rooms', services: 'invoices', quotations: 'contracts',
  approvals: 'alerts', rules: 'blockages', permissions: 'users',
};

const Layout: React.FC = () => {
  const { user, logout } = useAuth();
  const { addToast } = useToast();
  const [collapsed, setCollapsed] = useState(false);
  const role = user?.role || '';
  const visible = (path: string) => !PAGES[path][1] || can(user, PAGES[path][1]!);

  const handleLogout = async () => {
    if (!confirm(t('Sign out now?'))) return;
    try {
      await logout();
      addToast('success', t('Logged out successfully'));
    } catch {
      addToast('error', t('Failed to logout'));
    }
  };

  return (
    <div className={collapsed ? 'shell collapsed' : 'shell'}>
      <aside className="sidebar">
        <div className="brand">
          <strong>{collapsed ? 'PS' : 'Parkside Sunline'}</strong>
          <span>{t('Hotel · Hà Nội')}</span>
        </div>
        <nav className="nav">
          {GROUPS.map(([title, paths]) => paths.some(visible) && (
            <div key={title}>
              <div className="nav-title">{t(title)}</div>
              {paths.filter(visible).map((path) => (
                <NavLink key={path} to={`/${path}`} title={t(PAGES[path][0])}>
                  <Icon name={ALIAS[path] || path} />
                  <span>{t(PAGES[path][0])}</span>
                </NavLink>
              ))}
            </div>
          ))}
        </nav>
        <div className="user">
          <div className="avatar">{user?.username?.[0]}</div>
          <div className="who">
            {user?.first_name || user?.username}
            <small>{t(role)}</small>
          </div>
          <button className="icon-btn" onClick={handleLogout} title={t('Logout')} aria-label={t('Logout')}>
            <Icon name="logout" />
          </button>
        </div>
      </aside>
      <main className="main">
        <header className="topbar">
          <button className="icon-btn" onClick={() => setCollapsed(!collapsed)} aria-label={t('Toggle menu')}>
            <Icon name="menu" />
          </button>
          <time>{new Date().toLocaleDateString(lang === 'vi' ? 'vi-VN' : 'en-GB', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' })}</time>
          {can(user, 'alerts') && <Bell />}
          <button className="icon-btn lang" onClick={switchLanguage} title="Tiếng Việt / English">
            {lang === 'vi' ? 'EN' : 'VI'}
          </button>
        </header>
        <Outlet />
      </main>
    </div>
  );
};

export default Layout;
