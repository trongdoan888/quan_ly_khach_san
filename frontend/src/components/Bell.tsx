import React, { useEffect, useRef, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import api from '../services/api';
import { useToast } from '../contexts/ToastContext';
import { t } from '../i18n';

// ponytail: polls every 30s; switch to websockets if the desk needs instant alerts
const Bell: React.FC = () => {
  const [alerts, setAlerts] = useState<any[]>([]);
  const [open, setOpen] = useState(false);
  const newest = useRef<number | null>(null);
  const { addToast } = useToast();
  const { pathname } = useLocation();

  const load = async () => {
    try {
      const rows: any[] = (await api.get('/alerts/')).data.results;
      const latest = rows[0]?.id ?? 0;
      if (newest.current !== null) {
        rows.filter((a) => a.id > newest.current!).slice(0, 3)
          .forEach((a) => addToast('info', `${t(a.kind)}: ${a.message}`));
      }
      newest.current = latest;
      setAlerts(rows);
    } catch {
      // stays quiet; the next poll tries again
    }
  };

  useEffect(() => {
    load();
    const timer = setInterval(load, 30000);
    return () => clearInterval(timer);
  }, []);

  useEffect(() => setOpen(false), [pathname]);

  const unread = alerts.filter((a) => !a.is_read).length;

  const readAll = async () => {
    await api.post('/alerts/read_all/');
    load();
  };

  return (
    <div className="bell">
      <button className="icon-btn" aria-label={t('Alerts')} title={t('Alerts')} onClick={() => { setOpen(!open); load(); }}>
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <path d="M6 16v-5a6 6 0 0 1 12 0v5l2 2H4zM10 21h4" />
        </svg>
        {unread > 0 && <b>{unread > 99 ? '99+' : unread}</b>}
      </button>
      {open && (
        <div className="bell-menu">
          <div className="bell-head">
            <strong>{t('Alerts')}</strong>
            {unread > 0 && <button onClick={readAll}>{t('Mark all read')}</button>}
          </div>
          {alerts.length === 0 && <div className="bell-item">{t('No alerts.')}</div>}
          {alerts.slice(0, 8).map((a) => (
            <div className={a.is_read ? 'bell-item' : 'bell-item unread'} key={a.id}>
              <small>{t(a.kind)} · {new Date(a.created_at).toLocaleString()}</small>
              {a.message}
            </div>
          ))}
          <Link className="bell-item" to="/alerts">{t('View all')}</Link>
        </div>
      )}
    </div>
  );
};

export default Bell;
