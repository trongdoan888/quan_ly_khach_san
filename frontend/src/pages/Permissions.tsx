import React, { useEffect, useState } from 'react';
import api from '../services/api';
import { t } from '../i18n';
import { useToast } from '../contexts/ToastContext';
import { errorText } from './Resource';

// UC05: tick what each role may view and change. Takes effect on the next request.
const Permissions: React.FC = () => {
  const [data, setData] = useState<any>(null);
  const [role, setRole] = useState('receptionist');
  const { addToast } = useToast();

  useEffect(() => {
    api.get('/permissions/').then((r) => setData(r.data)).catch((e) => addToast('error', errorText(e)));
  }, []);

  if (!data) return <div className="spinner" />;
  const rights: Record<string, boolean[]> = data.roles[role];

  const toggle = (module: string, index: number) => {
    const next = [...rights[module]];
    next[index] = !next[index];
    if (index === 1 && next[1]) next[0] = true;
    if (index === 0 && !next[0]) next[1] = false;
    setData({ ...data, roles: { ...data.roles, [role]: { ...rights, [module]: next } } });
  };

  const save = async () => {
    try {
      setData((await api.put('/permissions/', { role, permissions: rights })).data);
      addToast('success', t('Done'));
    } catch (error) {
      addToast('error', errorText(error));
    }
  };

  return (
    <div>
      <h1 style={{ marginBottom: '1.5rem' }}>{t('Permissions')}</h1>
      <div style={{ display: 'flex', gap: '1rem', marginBottom: '1rem' }}>
        <select className="form-select" style={{ maxWidth: 240 }} value={role} onChange={(e) => setRole(e.target.value)}>
          {Object.keys(data.roles).filter((r) => r !== 'admin').map((r) => <option key={r} value={r}>{t(r)}</option>)}
        </select>
        <button className="btn btn-primary" onClick={save}>{t('Save')}</button>
      </div>
      <div className="card">
        <table className="table">
          <thead><tr><th>{t('Module')}</th><th>{t('View')}</th><th>{t('Change')}</th></tr></thead>
          <tbody>
            {data.modules.map((module: string) => (
              <tr key={module}>
                <td>{t(`module.${module}`)}</td>
                {[0, 1].map((i) => <td key={i}><input type="checkbox" checked={rights[module][i]} onChange={() => toggle(module, i)} /></td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
};

export default Permissions;
