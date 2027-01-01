import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import api from '../services/api';
import { reservationService, DashboardStats } from '../services/reservationService';
import { useAuth } from '../contexts/AuthContext';
import { useToast } from '../contexts/ToastContext';

const iso = (day: Date) => day.toLocaleDateString('sv-SE');

const Dashboard: React.FC = () => {
  const [stats, setStats] = useState<DashboardStats | null>(null);
  const [alerts, setAlerts] = useState<any[]>([]);
  const [kpi, setKpi] = useState<{ adr: number; revpar: number; revenue: number } | null>(null);
  const { user } = useAuth();
  const { addToast } = useToast();

  useEffect(() => {
    reservationService.getStatistics().then(setStats).catch(() => addToast('error', 'Failed to load dashboard statistics'));
    api.get('/alerts/').then((r) => setAlerts(r.data.results)).catch(() => {}); // FOM, accountant and admin only
    const now = new Date();
    const start = iso(new Date(now.getFullYear(), now.getMonth(), 1));
    const end = iso(new Date(now.getFullYear(), now.getMonth() + 1, 0));
    api.get('/reports/', { params: { start, end, group: 'month' } }).then((r) => setKpi(r.data)).catch(() => {});
  }, []);

  const cards: [string, React.ReactNode][] = [
    ['Occupancy Rate', `${stats?.occupancy_rate ?? 0}%`],
    ['Revenue (this month)', kpi?.revenue.toLocaleString() ?? '—'],
    ['ADR (this month)', kpi?.adr.toLocaleString() ?? '—'],
    ['RevPAR (this month)', kpi?.revpar.toLocaleString() ?? '—'],
    ['Available Rooms', `${stats?.available_rooms ?? 0} / ${stats?.total_rooms ?? 0}`],
    ['Occupied Rooms', stats?.occupied_rooms ?? 0],
    ['Active Reservations', stats?.active_reservations ?? 0],
    ['Total Customers', stats?.total_customers ?? 0],
  ];

  return (
    <div>
      <section className="hero">
        <div>
          <div className="eyebrow">Parkside Sunline Hotel</div>
          <h1>Welcome, {user?.first_name || user?.username}</h1>
          <p>Here is how the house looks today.</p>
        </div>
        <div className="actions">
          <Link className="btn btn-gold" to="/reservations">New reservation</Link>
          {user?.role !== 'accountant' && <Link className="btn btn-ghost" to="/room-map">Room map</Link>}
          <Link className="btn btn-ghost" to="/reports">Reports</Link>
        </div>
      </section>

      <div className="stats">
        {cards.map(([title, value]) => (
          <div className="stat" key={title}>
            <small>{title}</small>
            <strong>{value}</strong>
            <i />
          </div>
        ))}
      </div>

      <div className="panels">
        <div className="card">
          <h3>Latest alerts</h3>
          <p style={{ color: 'var(--text-light)', marginBottom: '0.75rem' }}>
            {stats?.pending_conflicts || 0} booking conflict(s) waiting for review
          </p>
          {alerts.length === 0 && <div className="list-row">No alerts.</div>}
          {alerts.slice(0, 5).map((a) => (
            <div className="list-row" key={a.id}>
              {a.message}
              <small>{new Date(a.created_at).toLocaleString()}</small>
            </div>
          ))}
        </div>
        <div className="card">
          <h3 style={{ marginBottom: '0.75rem' }}>Today</h3>
          <div className="big-count"><span>Check-ins</span><strong>{stats?.today_checkins ?? 0}</strong></div>
          <div className="big-count"><span>Check-outs</span><strong>{stats?.today_checkouts ?? 0}</strong></div>
        </div>
      </div>
    </div>
  );
};

export default Dashboard;
