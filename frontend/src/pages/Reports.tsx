import React, { useEffect, useState } from 'react';
import { t } from '../i18n';
import api from '../services/api';
import { useToast } from '../contexts/ToastContext';
import { errorText } from './Resource';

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

  const table = (title: string, key: string, rows: any[]) => (
    <div className="card" style={{ marginTop: '1.5rem' }}>
      <table className="table">
        <thead><tr><th>{t(title)}</th><th>{t('Revenue')}</th></tr></thead>
        <tbody>{rows.map((r) => <tr key={r[key]}><td>{t(r[key])}</td><td>{r.revenue}</td></tr>)}</tbody>
      </table>
    </div>
  );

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
        </>
      )}
    </div>
  );
};

export default Reports;
