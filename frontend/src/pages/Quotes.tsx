import React, { useState } from 'react';
import { t } from '../i18n';
import api from '../services/api';
import { useToast } from '../contexts/ToastContext';
import { errorText } from './Resource';
import { SOURCES } from './resources';

const Quotes: React.FC = () => {
  const [query, setQuery] = useState({ check_in_date: '', check_out_date: '', source: 'walk_in' });
  const [rows, setRows] = useState<any[] | null>(null);
  const { addToast } = useToast();

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      setRows((await api.get('/quote/', { params: query })).data);
    } catch (error) {
      addToast('error', errorText(error));
    }
  };

  return (
    <div>
      <h1 style={{ marginBottom: '1.5rem' }}>{t('Quotes')}</h1>
      <form onSubmit={submit} style={{ display: 'flex', gap: '1rem', marginBottom: '1.5rem' }}>
        {(['check_in_date', 'check_out_date'] as const).map((k) => (
          <input key={k} className="form-input" type="date" required value={query[k]} onChange={(e) => setQuery({ ...query, [k]: e.target.value })} />
        ))}
        <select className="form-select" value={query.source} onChange={(e) => setQuery({ ...query, source: e.target.value })}>
          {SOURCES.map((s) => <option key={s} value={s}>{t(s)}</option>)}
        </select>
        <button className="btn btn-primary">{t('Get quote')}</button>
      </form>
      {rows && (
        <div className="card">
          <table className="table">
            <thead><tr><th>{t('Room')}</th><th>{t('Type')}</th><th>{t('Capacity')}</th><th>{t('Total')}</th><th>{t('Commission')}</th><th>{t('Net')}</th></tr></thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.room}><td>{r.room}</td><td>{r.room_type}</td><td>{r.capacity}</td><td>{r.total}</td><td>{r.commission}</td><td>{r.net}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
};

export default Quotes;
