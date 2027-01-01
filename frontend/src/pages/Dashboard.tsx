import React, { useState, useEffect } from 'react';
import { reservationService, DashboardStats } from '../services/reservationService';
import api from '../services/api';
import { useToast } from '../contexts/ToastContext';
import { useNavigate } from 'react-router-dom';

const Dashboard: React.FC = () => {
  const [stats, setStats] = useState<DashboardStats | null>(null);
  const [loading, setLoading] = useState(true);
  const [alerts, setAlerts] = useState<any[]>([]);
  const [kpi, setKpi] = useState<{ adr: number; revpar: number } | null>(null);
  useEffect(() => {
    const now = new Date();
    const iso = (day: Date) => day.toLocaleDateString('sv-SE');
    const start = iso(new Date(now.getFullYear(), now.getMonth(), 1));
    const end = iso(new Date(now.getFullYear(), now.getMonth() + 1, 0));
    api.get('/reports/', { params: { start, end, group: 'month' } }).then((r) => setKpi(r.data)).catch(() => {});
  }, []);
  useEffect(() => {
    api.get('/alerts/').then((r) => setAlerts(r.data.results)).catch(() => {}); // FOM, accountant and admin only
  }, []);
  const { addToast } = useToast();
  const navigate = useNavigate();

  useEffect(() => {
    fetchStats();
  }, []);

  const fetchStats = async () => {
    try {
      setLoading(true);
      const data = await reservationService.getStatistics();
      setStats(data);
    } catch (error) {
      addToast('error', 'Failed to load dashboard statistics');
    } finally {
      setLoading(false);
    }
  };

  if (loading) {
    return (
      <div style={{ display: 'flex', justifyContent: 'center', alignItems: 'center', height: '400px' }}>
        <div className="spinner"></div>
      </div>
    );
  }

  const statCards = [
    {
      title: 'Total Rooms',
      value: stats?.total_rooms || 0,
      icon: '🏠',
      color: '#0F172A',
    },
    {
      title: 'Available Rooms',
      value: stats?.available_rooms || 0,
      icon: '✅',
      color: '#10B981',
    },
    {
      title: 'Occupied Rooms',
      value: stats?.occupied_rooms || 0,
      icon: '🔑',
      color: '#F59E0B',
    },
    {
      title: 'Active Reservations',
      value: stats?.active_reservations || 0,
      icon: '📅',
      color: '#3B82F6',
    },
    {
      title: 'Total Customers',
      value: stats?.total_customers || 0,
      icon: '👥',
      color: '#8B5CF6',
    },
    {
      title: 'Occupancy Rate',
      value: `${stats?.occupancy_rate || 0}%`,
      icon: '📊',
      color: '#C9A227',
    },
    { title: 'ADR (this month)', value: kpi?.adr ?? '—', icon: '💵', color: '#0EA5E9' },
    { title: 'RevPAR (this month)', value: kpi?.revpar ?? '—', icon: '📈', color: '#14B8A6' },
  ];

  return (
    <div>
      <div style={{ marginBottom: '2rem' }}>
        <h1 style={{ marginBottom: '0.5rem' }}>Dashboard</h1>
        <p style={{ color: '#6B7280' }}>Welcome to your hotel management dashboard</p>
      </div>

      {/* Stats Grid */}
      <div className="grid grid-cols-3" style={{ gap: '1.5rem', marginBottom: '2rem' }}>
        {statCards.map((stat, index) => (
          <div
            key={index}
            className="card"
            style={{
              padding: '1.5rem',
              borderLeft: `4px solid ${stat.color}`,
              transition: 'transform 0.2s ease, box-shadow 0.2s ease',
            }}
            onMouseEnter={(e) => {
              e.currentTarget.style.transform = 'translateY(-4px)';
              e.currentTarget.style.boxShadow = '0 20px 25px -5px rgba(0, 0, 0, 0.1)';
            }}
            onMouseLeave={(e) => {
              e.currentTarget.style.transform = 'translateY(0)';
              e.currentTarget.style.boxShadow = '0 4px 6px -1px rgba(0, 0, 0, 0.1)';
            }}
          >
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: '1rem' }}>
              <div style={{ fontSize: '2rem' }}>{stat.icon}</div>
            </div>
            <div style={{ fontSize: '2rem', fontWeight: 600, color: '#0F172A', marginBottom: '0.5rem' }}>
              {stat.value}
            </div>
            <div style={{ fontSize: '0.875rem', color: '#6B7280', marginBottom: '0.25rem' }}>
              {stat.title}
            </div>
          </div>
        ))}
      </div>

      {/* Today's Activity */}
      <div className="grid grid-cols-2" style={{ gap: '1.5rem' }}>
        <div className="card">
          <div className="card-header">
            <h3 style={{ fontSize: '1.25rem', marginBottom: '0.5rem' }}>Latest alerts</h3>
            <p style={{ color: '#6B7280', fontSize: '0.875rem' }}>{stats?.pending_conflicts || 0} booking conflict(s) waiting for review</p>
          </div>
          <div className="card-body">
            {alerts.length === 0 && <p>No alerts.</p>}
            {alerts.slice(0, 5).map((a) => (
              <div key={a.id} style={{ padding: '0.75rem 0', borderBottom: '1px solid #E5E7EB' }}>
                <div style={{ fontSize: '0.875rem', fontWeight: 500 }}>{a.message}</div>
                <div style={{ fontSize: '0.75rem', color: '#6B7280' }}>{new Date(a.created_at).toLocaleString()}</div>
              </div>
            ))}
          </div>
        </div>

        <div className="card">
          <div className="card-header">
            <h3 style={{ fontSize: '1.25rem', marginBottom: '0.5rem' }}>Quick Actions</h3>
            <p style={{ color: '#6B7280', fontSize: '0.875rem' }}>Common tasks</p>
          </div>
          <div className="card-body">
            <div style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem' }}>
              <button 
                className="btn btn-secondary" 
                style={{ justifyContent: 'flex-start' }}
                onClick={() => {
                  addToast('info', 'Navigating to Reservations page');
                  navigate('/reservations');
                }}
              >
                <span>➕</span> New Reservation
              </button>
              <button 
                className="btn btn-secondary" 
                style={{ justifyContent: 'flex-start' }}
                onClick={() => {
                  addToast('info', 'Navigating to Customers page');
                  navigate('/customers');
                }}
              >
                <span>👤</span> Add Customer
              </button>
              <button 
                className="btn btn-secondary" 
                style={{ justifyContent: 'flex-start' }}
                onClick={() => {
                  addToast('info', 'Navigating to Rooms page');
                  navigate('/rooms');
                }}
              >
                <span>🏠</span> Add Room
              </button>
              <button 
                className="btn btn-secondary" 
                style={{ justifyContent: 'flex-start' }}
                onClick={() => {
                  addToast('info', 'Navigating to Availability page');
                  navigate('/availability');
                }}
              >
                <span>🔍</span> Check Availability
              </button>
              <button 
                className="btn btn-secondary" 
                style={{ justifyContent: 'flex-start' }}
                onClick={() => navigate('/reports')}
              >
                <span>📊</span> View Reports
              </button>
            </div>
          </div>
        </div>
      </div>

      {/* Additional Stats */}
      <div className="card" style={{ marginTop: '1.5rem' }}>
        <div className="card-header">
          <h3 style={{ fontSize: '1.25rem', marginBottom: '0.5rem' }}>Today's Overview</h3>
          <p style={{ color: '#6B7280', fontSize: '0.875rem' }}>Check-ins and check-outs for today</p>
        </div>
        <div className="card-body">
          <div className="grid grid-cols-2" style={{ gap: '2rem' }}>
            <div style={{ textAlign: 'center', padding: '2rem', backgroundColor: '#F8F7F3', borderRadius: '12px' }}>
              <div style={{ fontSize: '3rem', marginBottom: '0.5rem' }}>📥</div>
              <div style={{ fontSize: '2rem', fontWeight: 600, color: '#0F172A', marginBottom: '0.5rem' }}>
                {stats?.today_checkins || 0}
              </div>
              <div style={{ fontSize: '0.875rem', color: '#6B7280' }}>Today's Check-ins</div>
            </div>
            <div style={{ textAlign: 'center', padding: '2rem', backgroundColor: '#F8F7F3', borderRadius: '12px' }}>
              <div style={{ fontSize: '3rem', marginBottom: '0.5rem' }}>📤</div>
              <div style={{ fontSize: '2rem', fontWeight: 600, color: '#0F172A', marginBottom: '0.5rem' }}>
                {stats?.today_checkouts || 0}
              </div>
              <div style={{ fontSize: '0.875rem', color: '#6B7280' }}>Today's Check-outs</div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};

export default Dashboard;
