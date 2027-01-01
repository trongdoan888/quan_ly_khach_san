import React, { useEffect, useState } from 'react';
import { t } from '../i18n';
import api from '../services/api';
import { useToast } from '../contexts/ToastContext';
import { errorText } from './Resource';
import { download } from '../services/files';

const iso = (d: Date) => d.toLocaleDateString('sv-SE');

const Reports: React.FC = () => {
  const now = new Date();
  const [query, setQuery] = useState({
    start: iso(new Date(now.getFullYear(), now.getMonth(), 1)),
    end: iso(new Date(now.getFullYear(), now.getMonth() + 1, 0)),
    group: 'day',
  });
  const [data, setData] = useState<any>(null);
  const { addToast } = useToast();

  useEffect(() => {
    api.get('/reports/', { params: query }).then((r) => setData(r.data)).catch((e) => addToast('error', errorText(e)));
  }, [query]);

  // a CSS bar next to each figure is the whole chart
  const table = (title: string, key: string, rows: any[]) => {
    const top = Math.max(1, ...rows.map((r) => r.revenue));
    return (
      <div className="card" style={{ marginTop: '1.5rem' }}>
        <table className="table">
          <thead><tr><th>{t(title)}</th><th>{t('Revenue')}</th><th style={{ width: '50%' }} /></tr></thead>
          <tbody>{rows.map((r) => (
            <tr key={r[key]}>
              <td>{t(r[key])}</td><td>{r.revenue}</td>
              <td><div style={{ width: `${(r.revenue / top) * 100}%`, height: 10, background: '#B8935A', borderRadius: 5 }} /></td>
            </tr>
          ))}</tbody>
        </table>
      </div>
    );
  };

  const exportCsv = (type: string) => download('/export/', { type, start: query.start, end: query.end })
    .then((warning) => warning && addToast('error', t(warning)))
    .catch(() => addToast('error', t('Request failed')));

  return (
    <div>
      <h1 style={{ marginBottom: '1.5rem' }}>{t('Reports & KPI')}</h1>
      <div style={{ display: 'flex', gap: '1rem', marginBottom: '1.5rem' }}>
        <input className="form-input" type="date" value={query.start} onChange={(e) => setQuery({ ...query, start: e.target.value })} />
        <input className="form-input" type="date" value={query.end} onChange={(e) => setQuery({ ...query, end: e.target.value })} />
        <select className="form-select" value={query.group} onChange={(e) => setQuery({ ...query, group: e.target.value })}>
          <option value="day">{t('By day')}</option>
          <option value="week">{t('By week')}</option>
          <option value="month">{t('By month')}</option>
        </select>
        {[['revenue', 'Revenue CSV'], ['commission', 'Channel commission CSV'], ['staff', 'Payroll commission CSV']].map(([type, label]) => (
          <button key={type} type="button" className="btn btn-secondary" onClick={() => exportCsv(type)}>{t(label)}</button>
        ))}
      </div>
      {data && (
        <>
          <div className="grid grid-cols-4" style={{ gap: '1rem' }}>
            {[['Revenue', data.revenue], ['ADR', data.adr], ['RevPAR', data.revpar], ['Occupancy', `${data.occupancy}%`]].map(([label, value]) => (
              <div className="card" key={label}><div className="card-body"><div>{t(label as string)}</div><h2>{value}</h2></div></div>
            ))}
          </div>
          {table('Period', 'period', data.by_period)}
          {table('Source', 'source', data.by_source)}
          {data.revenue === 0 && <p style={{ marginTop: '1rem' }}>{t('No data for the chosen period.')}</p>}
          <div className="card" style={{ marginTop: '1.5rem' }}>
            <table className="table">
              <thead><tr>{['Staff member', 'Bookings', 'Cancelled', 'Revenue', 'Commission'].map((h) => <th key={h}>{t(h)}</th>)}</tr></thead>
              <tbody>{data.staff.map((s: any) => (
                <tr key={s.staff}><td>{s.staff}</td><td>{s.bookings}</td><td>{s.cancelled}</td><td>{s.revenue}</td><td>{s.commission}</td></tr>
              ))}</tbody>
            </table>
          </div>
        </>
      )}
    </div>
  );
};

export default Reports;
