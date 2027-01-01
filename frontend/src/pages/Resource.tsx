// One table + form screen for every simple record type; the screens are described in resources.ts.
import React, { useCallback, useEffect, useState } from 'react';
import { t } from '../i18n';
import api from '../services/api';
import { useToast } from '../contexts/ToastContext';
import { useAuth } from '../contexts/AuthContext';
import type { Action, Field, ResourceConfig } from './resources';
import { can } from '../services/can';
import { download, printRecord } from '../services/files';

type Row = Record<string, any>;

const rowsOf = (data: any): Row[] => (Array.isArray(data) ? data : data.results);

export const errorText = (error: any): string => {
  const data = error.response?.data;
  if (!data || typeof data !== 'object') return t('Request failed');
  return Object.entries(data).map(([k, v]) => `${k}: ${Array.isArray(v) ? v.join(', ') : v}`).join('; ');
};

// columns holding codes that have a translation
const ENUMS = ['status', 'refund_status', 'method', 'source', 'role', 'kind', 'action', 'label'];

const show = (value: any) => {
  if (value === null || value === undefined || value === '') return '—';
  if (typeof value === 'boolean') return value ? t('yes') : t('no');
  if (typeof value === 'object') return JSON.stringify(value);
  if (typeof value === 'string' && /^\d{4}-\d\d-\d\dT/.test(value)) return new Date(value).toLocaleString();
  return String(value);
};

const Resource: React.FC<{ config: ResourceConfig }> = ({ config }) => {
  const { endpoint, title, columns, fields = [], actions = [] } = config;
  const { user } = useAuth();
  const { addToast } = useToast();
  const role = user?.role || '';
  const canWrite = can(user, config.module, true);
  const allowed = (a: Action) => (a.roles ? role === 'admin' || a.roles.includes(role) : canWrite);
  const [query, setQuery] = useState('');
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
    fields.filter((f) => f.from && canWrite).forEach(async (f) => {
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
      addToast('success', t('Done'));
      setForm(null);
      load();
    } catch (error) {
      addToast('error', errorText(error));
    }
  };

  const act = async (a: Action, row: Row) => {
    const url = a.url || `/${endpoint}/${row.id}/${a.path}/`;
    if (a.kind === 'print') {
      const names = [...new Set([...columns, ...fields.map((f) => f.name)])].filter((c) => c !== 'status');
      printRecord(`${t(title)} ${row.number || row.code || row.id}`, names.map((c) => [t(c.replace(/_/g, ' ')), show(row[c])]));
    } else if (a.kind === 'download') {
      download(url).catch(() => addToast('error', t('Request failed')));
    } else if (a.kind === 'upload') {
      const picker = document.createElement('input');
      picker.type = 'file';
      picker.accept = '.pdf,.docx,.jpg,.jpeg,.png';
      picker.onchange = () => {
        const data = new FormData();
        data.append('file', picker.files![0]);
        run(() => api.post(url, data, { headers: { 'Content-Type': 'multipart/form-data' } }));
      };
      picker.click();
    } else {
      const answers: Row = {};
      for (const key of a.ask || []) {
        const value = window.prompt(t(key));
        if (value === null) return;
        answers[key] = value;
      }
      run(() => api.post(url, a.body ? a.body(row, answers) : answers));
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
          addToast('error', `${t(f.label)}: ${t('invalid JSON')}`);
          return;
        }
      } else {
        body[f.name] = f.type === 'checkbox' ? !!v : v ?? (f.type === 'date' && f.optional ? null : '');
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
          <option value="">{t('Select…')}</option>
          {list.map(([v, label]) => <option key={v} value={v}>{t(label)}</option>)}
        </select>
      );
    if (f.type === 'json') return <textarea className="form-textarea" rows={8} {...common} />;
    if (f.type === 'textarea') return <textarea className="form-textarea" rows={3} {...common} />;
    return <input className="form-input" type={f.type || 'text'} step={f.type === 'number' ? 'any' : undefined} {...common} />;
  };

  const hasRowButtons = actions.length > 0 || config.editable || config.removable;
  const needle = query.trim().toLowerCase();
  const shown = needle
    ? rows.filter((row) => columns.some((c) => `${show(row[c])} ${ENUMS.includes(c) && row[c] ? t(row[c]) : ''}`.toLowerCase().includes(needle)))
    : rows;

  return (
    <div>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1.5rem' }}>
        <h1>{t(title)}</h1>
        <div style={{ display: 'flex', gap: '0.5rem' }}>
          {config.toolbar && canWrite && (
            <button className="btn btn-secondary" onClick={() => run(() => api.post(`/${endpoint}/${config.toolbar!.path}/`))}>
              {t(config.toolbar.label)}
            </button>
          )}
          {fields.length > 0 && canWrite && config.endpoint !== 'rules' && (
            <button className="btn btn-primary" onClick={() => setForm({ ...config.defaults })}>{t('New')}</button>
          )}
        </div>
      </div>
      <input className="form-input" style={{ marginBottom: '1rem', maxWidth: 360 }} value={query}
        placeholder={t('Search…')} onChange={(e) => setQuery(e.target.value)} />
      <div className="card">
        <div className="table-container">
          <table className="table">
            <thead>
              <tr>
                {columns.map((c) => <th key={c}>{t(c.replace(/_/g, ' '))}</th>)}
                {hasRowButtons && <th>{t('Actions')}</th>}
              </tr>
            </thead>
            <tbody>
              {shown.length === 0 && (
                <tr><td colSpan={columns.length + 1} style={{ textAlign: 'center', padding: '2rem' }}>{t('No records')}</td></tr>
              )}
              {shown.map((row) => (
                <tr key={row.id}>
                  {columns.map((c) => <td key={c}>{ENUMS.includes(c) && row[c] ? t(row[c]) : show(row[c])}</td>)}
                  {hasRowButtons && (
                    <td>
                      <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap' }}>
                        {actions.filter((a) => allowed(a) && (!a.when || a.when(row))).map((a) => (
                          <button key={a.label} className="btn btn-sm btn-secondary" onClick={() => act(a, row)}>
                            {t(a.label)}
                          </button>
                        ))}
                        {config.editable && canWrite && (!config.rowWhen || config.rowWhen(row)) && (
                          <button className="btn btn-sm btn-secondary" onClick={() => edit(row)}>{t('Edit')}</button>
                        )}
                        {config.removable && canWrite && (!config.rowWhen || config.rowWhen(row)) && (
                          <button className="btn btn-sm btn-danger"
                            onClick={() => confirm(t(config.removeLabel || 'Delete this record?')) && run(() => api.delete(`/${endpoint}/${row.id}/`))}>
                            {t(config.removeLabel || 'Delete')}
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
          <button className="btn btn-secondary" disabled={page === 1} onClick={() => setPage(page - 1)}>{t('Previous')}</button>
          <button className="btn btn-secondary" disabled={!hasNext} onClick={() => setPage(page + 1)}>{t('Next')}</button>
        </div>
      )}
      {form && (
        <div className="modal-overlay" onClick={() => setForm(null)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <div className="modal-header"><h3>{form.id ? t('Edit') : t('New')} — {t(title)}</h3></div>
            <form onSubmit={submit}>
              <div className="modal-body">
                {fields.map((f) => (
                  <div className="form-group" key={f.name}>
                    <label className="form-label">{t(f.label)}</label>
                    {input(f)}
                  </div>
                ))}
              </div>
              <div className="modal-footer">
                <button type="button" className="btn btn-secondary" onClick={() => setForm(null)}>{t('Cancel')}</button>
                <button type="submit" className="btn btn-primary">{t('Save')}</button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};

export default Resource;
