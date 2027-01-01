// One table + form screen for every simple record type; the screens are described in resources.ts.
import React, { useCallback, useEffect, useState } from 'react';
import api from '../services/api';
import { useToast } from '../contexts/ToastContext';
import { useAuth } from '../contexts/AuthContext';
import type { Field, ResourceConfig } from './resources';

type Row = Record<string, any>;

const rowsOf = (data: any): Row[] => (Array.isArray(data) ? data : data.results);

export const errorText = (error: any): string => {
  const data = error.response?.data;
  if (!data || typeof data !== 'object') return 'Request failed';
  return Object.entries(data).map(([k, v]) => `${k}: ${Array.isArray(v) ? v.join(', ') : v}`).join('; ');
};

const show = (value: any) => {
  if (value === null || value === undefined || value === '') return '—';
  if (typeof value === 'boolean') return value ? 'yes' : 'no';
  if (typeof value === 'object') return JSON.stringify(value);
  if (typeof value === 'string' && /^\d{4}-\d\d-\d\dT/.test(value)) return new Date(value).toLocaleString();
  return String(value);
};

const Resource: React.FC<{ config: ResourceConfig }> = ({ config }) => {
  const { endpoint, title, columns, fields = [], actions = [] } = config;
  const { user } = useAuth();
  const { addToast } = useToast();
  const role = user?.role || '';
  const can = (roles?: string[]) => role === 'admin' || !!roles?.includes(role);
  const [rows, setRows] = useState<Row[]>([]);
  const [page, setPage] = useState(1);
  const [hasNext, setHasNext] = useState(false);
  const [options, setOptions] = useState<Record<string, [any, string][]>>({});
  const [form, setForm] = useState<Row | null>(null);

  const load = useCallback(async () => {
    try {
      const { data } = await api.get(`/${endpoint}/`, { params: { page } });
      setRows(rowsOf(data));
      setHasNext(!!data.next);
    } catch (error) {
      addToast('error', errorText(error));
    }
  }, [endpoint, page]);

  useEffect(() => { load(); }, [load]);

  useEffect(() => {
    fields.filter((f) => f.from && can(config.write)).forEach(async (f) => {
      try {
        const { data } = await api.get(`/${f.from!.endpoint}/`);
        setOptions((o) => ({ ...o, [f.name]: rowsOf(data).map((r) => [r[f.from!.value || 'id'], String(r[f.from!.label])]) }));
      } catch {
        // the dropdown stays empty if this role cannot read the list
      }
    });
  }, [endpoint, role]);

  const run = async (request: () => Promise<any>) => {
    try {
      await request();
      addToast('success', 'Done');
      setForm(null);
      load();
    } catch (error) {
      addToast('error', errorText(error));
    }
  };

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    const body: Row = {};
    for (const f of fields) {
      const v = form![f.name];
      if (f.type === 'password' && !v) continue; // blank keeps the stored secret
      if (f.type === 'json') {
        try {
          body[f.name] = JSON.parse(v || '[]');
        } catch {
          addToast('error', `${f.label}: invalid JSON`);
          return;
        }
      } else {
        body[f.name] = f.type === 'checkbox' ? !!v : v === '' && f.optional ? null : v ?? '';
      }
    }
    run(() => (form!.id ? api.patch(`/${endpoint}/${form!.id}/`, body) : api.post(`/${endpoint}/`, body)));
  };

  const edit = (row: Row) => {
    const copy: Row = { ...row };
    fields.forEach((f) => { if (f.type === 'json') copy[f.name] = JSON.stringify(row[f.name], null, 2); });
    setForm(copy);
  };

  const input = (f: Field) => {
    const common = {
      value: form![f.name] ?? '',
      required: !f.optional,
      onChange: (e: React.ChangeEvent<any>) => setForm({ ...form, [f.name]: e.target.value }),
    };
    if (f.type === 'checkbox')
      return <input type="checkbox" checked={!!form![f.name]} onChange={(e) => setForm({ ...form, [f.name]: e.target.checked })} />;
    const list = f.options ? f.options.map((o) => [o, o] as [any, string]) : f.from ? options[f.name] || [] : null;
    if (list)
      return (
        <select className="form-select" {...common}>
          <option value="">Select…</option>
          {list.map(([v, label]) => <option key={v} value={v}>{label}</option>)}
        </select>
      );
    if (f.type === 'json') return <textarea className="form-textarea" rows={8} {...common} />;
    return <input className="form-input" type={f.type || 'text'} step={f.type === 'number' ? 'any' : undefined} {...common} />;
  };

  const hasRowButtons = actions.length > 0 || config.editable || config.removable;

  return (
    <div>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1.5rem' }}>
        <h1>{title}</h1>
        <div style={{ display: 'flex', gap: '0.5rem' }}>
          {config.toolbar && can(config.write) && (
            <button className="btn btn-secondary" onClick={() => run(() => api.post(`/${endpoint}/${config.toolbar!.path}/`))}>
              {config.toolbar.label}
            </button>
          )}
          {fields.length > 0 && can(config.write) && (
            <button className="btn btn-primary" onClick={() => setForm({ ...config.defaults })}>➕ New</button>
          )}
        </div>
      </div>
      <div className="card">
        <div className="table-container">
          <table className="table">
            <thead>
              <tr>
                {columns.map((c) => <th key={c}>{c.replace(/_/g, ' ')}</th>)}
                {hasRowButtons && <th>Actions</th>}
              </tr>
            </thead>
            <tbody>
              {rows.length === 0 && (
                <tr><td colSpan={columns.length + 1} style={{ textAlign: 'center', padding: '2rem' }}>No records</td></tr>
              )}
              {rows.map((row) => (
                <tr key={row.id}>
                  {columns.map((c) => <td key={c}>{show(row[c])}</td>)}
                  {hasRowButtons && (
                    <td>
                      <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap' }}>
                        {actions.filter((a) => can(a.roles) && (!a.when || a.when(row))).map((a) => (
                          <button key={a.path} className="btn btn-sm btn-secondary"
                            onClick={() => run(() => api.post(`/${endpoint}/${row.id}/${a.path}/`))}>
                            {a.label}
                          </button>
                        ))}
                        {config.editable && can(config.write) && (
                          <button className="btn btn-sm btn-secondary" onClick={() => edit(row)}>Edit</button>
                        )}
                        {config.removable && can(config.write) && (
                          <button className="btn btn-sm btn-danger"
                            onClick={() => confirm('Delete this record?') && run(() => api.delete(`/${endpoint}/${row.id}/`))}>
                            Delete
                          </button>
                        )}
                      </div>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
      {(page > 1 || hasNext) && (
        <div style={{ display: 'flex', gap: '0.5rem', marginTop: '1rem' }}>
          <button className="btn btn-secondary" disabled={page === 1} onClick={() => setPage(page - 1)}>Previous</button>
          <button className="btn btn-secondary" disabled={!hasNext} onClick={() => setPage(page + 1)}>Next</button>
        </div>
      )}
      {form && (
        <div className="modal-overlay" onClick={() => setForm(null)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <div className="modal-header"><h3>{form.id ? 'Edit' : 'New'} — {title}</h3></div>
            <form onSubmit={submit}>
              <div className="modal-body">
                {fields.map((f) => (
                  <div className="form-group" key={f.name}>
                    <label className="form-label">{f.label}</label>
                    {input(f)}
                  </div>
                ))}
              </div>
              <div className="modal-footer">
                <button type="button" className="btn btn-secondary" onClick={() => setForm(null)}>Cancel</button>
                <button type="submit" className="btn btn-primary">Save</button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};

export default Resource;
