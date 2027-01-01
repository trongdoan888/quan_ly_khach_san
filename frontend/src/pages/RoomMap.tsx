import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { t } from '../i18n';
import api from '../services/api';
import { useAuth } from '../contexts/AuthContext';
import { useToast } from '../contexts/ToastContext';
import { can } from '../services/can';
import { errorText } from './Resource';

const colors: Record<string, string> = {
  available: '#3F7D5C', booked: '#B8935A', occupied: '#A8433A', blocked: '#9A958C', dirty: '#8A6D3B', cleaning: '#3D6E8F',
};
const BOOKABLE = ['available', 'dirty', 'cleaning'];

const RoomMap: React.FC = () => {
  const today = new Date().toLocaleDateString('sv-SE');
  const [date, setDate] = useState(today);
  const [rooms, setRooms] = useState<any[]>([]);
  const [filter, setFilter] = useState({ floor: '', type: '', state: '' });
  const [picked, setPicked] = useState<any>(null);
  const [form, setForm] = useState({ guest_name: '', customer: '', nights: 1 });
  const [customers, setCustomers] = useState<any[]>([]);
  const { user } = useAuth();
  const { addToast } = useToast();
  const navigate = useNavigate();
  const canBook = can(user, 'reservations', true);
  const canStatus = can(user, 'room_status', true);

  const load = () => api.get('/room-map/', { params: { date } }).then((r) => setRooms(r.data)).catch((e) => addToast('error', errorText(e)));
  useEffect(() => { load(); }, [date]);
  useEffect(() => {
    if (canBook) api.get('/customers/').then((r) => setCustomers(r.data.results)).catch(() => {});
  }, []);

  const book = async (e: React.FormEvent) => {
    e.preventDefault();
    if (picked.state !== 'available' && !confirm(t('The room is not clean yet. Book it anyway?'))) return;
    try {
      const { data } = await api.post('/reservations/quick/', { ...form, room: picked.id, check_in_date: date });
      addToast('success', t('Reservation created successfully'));
      navigate(`/reservations?search=${data.reservation_number}`);
    } catch (error) {
      addToast('error', errorText(error));
    }
  };

  const setStatus = async (status: string) => {
    try {
      await api.patch(`/rooms/${picked.id}/`, { status });
      addToast('success', t('Done'));
      setPicked(null);
      load();
    } catch (error) {
      addToast('error', errorText(error));
    }
  };

  const open = (room: any) => {
    if (!canBook && !canStatus) return;
    setForm({ guest_name: '', customer: '', nights: 1 });
    setPicked(room);
  };

  const options = (key: string) => [...new Set(rooms.map((r) => r[key]))];
  const shown = rooms.filter((r) => (!filter.floor || String(r.floor) === filter.floor)
    && (!filter.type || r.room_type === filter.type) && (!filter.state || r.state === filter.state));
  const select = (key: 'floor' | 'type' | 'state', label: string, values: any[]) => (
    <select className="form-select" style={{ maxWidth: 200 }} value={filter[key]} onChange={(e) => setFilter({ ...filter, [key]: e.target.value })}>
      <option value="">{t(label)}</option>
      {values.map((v) => <option key={v} value={v}>{key === 'state' ? t(v) : v}</option>)}
    </select>
  );

  return (
    <div>
      <h1 style={{ marginBottom: '1rem' }}>{t('Room map')}</h1>
      <div style={{ display: 'flex', gap: '0.75rem', flexWrap: 'wrap' }}>
        <input className="form-input" type="date" value={date} onChange={(e) => setDate(e.target.value)} style={{ maxWidth: 200 }} />
        {select('floor', 'All floors', options('floor'))}
        {select('type', 'All room types', options('room_type'))}
        {select('state', 'All Status', Object.keys(colors))}
      </div>
      <div style={{ display: 'flex', gap: '1rem', margin: '1rem 0', flexWrap: 'wrap' }}>
        {Object.entries(colors).map(([state, color]) => <span key={state} style={{ borderLeft: `4px solid ${color}`, paddingLeft: '0.5rem' }}>{t(state)}</span>)}
      </div>
      {[...new Set(shown.map((r) => r.floor))].map((floor) => (
        <div key={floor}>
          <h3>{t('Floor')} {floor}</h3>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.75rem', margin: '0.5rem 0 1rem' }}>
            {shown.filter((r) => r.floor === floor).map((r) => (
              <button type="button" key={r.id} className="stat" onClick={() => open(r)}
                style={{ borderTop: `3px solid ${colors[r.state]}`, padding: '0.85rem 1rem', minWidth: 132, textAlign: 'left', cursor: 'pointer', font: 'inherit' }}>
                <strong>{r.room_number}</strong>
                <div>{r.room_type}</div>
                <small style={{ color: colors[r.state] }}>{t(r.state)}</small>
              </button>
            ))}
          </div>
        </div>
      ))}
      {picked && (
        <div className="modal-overlay" onClick={() => setPicked(null)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <div className="modal-header"><h3>{t('Room')} {picked.room_number} — {t(picked.state)}</h3></div>
            <div className="modal-body">
              {canStatus && picked.status !== 'occupied' && (
                <div className="form-group">
                  <label className="form-label">{t('Room status')}</label>
                  <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap' }}>
                    {['available', 'dirty', 'cleaning', 'maintenance'].filter((s) => s !== picked.status).map((s) => (
                      <button key={s} type="button" className="btn btn-sm btn-secondary" onClick={() => setStatus(s)}>{t(s)}</button>
                    ))}
                  </div>
                </div>
              )}
              {canBook && BOOKABLE.includes(picked.state) && date >= today && (
                <form onSubmit={book}>
                  <div className="form-group">
                    <label className="form-label">{t('Returning guest')}</label>
                    <select className="form-select" value={form.customer} onChange={(e) => setForm({ ...form, customer: e.target.value })}>
                      <option value="">{t('New guest')}</option>
                      {customers.map((c) => <option key={c.customer_id} value={c.customer_id}>{c.full_name} · {c.phone}</option>)}
                    </select>
                  </div>
                  {!form.customer && (
                    <div className="form-group">
                      <label className="form-label">{t('Guest name')}</label>
                      <input className="form-input" required value={form.guest_name} onChange={(e) => setForm({ ...form, guest_name: e.target.value })} />
                    </div>
                  )}
                  <div className="form-group">
                    <label className="form-label">{t('Nights')}</label>
                    <input className="form-input" type="number" min={1} max={90} required value={form.nights} onChange={(e) => setForm({ ...form, nights: Number(e.target.value) })} />
                  </div>
                  <button className="btn btn-primary">{t('Create booking')}</button>
                </form>
              )}
            </div>
            <div className="modal-footer"><button type="button" className="btn btn-secondary" onClick={() => setPicked(null)}>{t('Close')}</button></div>
          </div>
        </div>
      )}
    </div>
  );
};

export default RoomMap;
