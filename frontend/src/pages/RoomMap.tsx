import React, { useEffect, useState } from 'react';
import { t } from '../i18n';
import api from '../services/api';
import { useToast } from '../contexts/ToastContext';
import { errorText } from './Resource';

const colors: Record<string, string> = { available: '#3F7D5C', booked: '#B8935A', occupied: '#A8433A', blocked: '#9A958C' };

const RoomMap: React.FC = () => {
  const [date, setDate] = useState(new Date().toLocaleDateString('sv-SE'));
  const [rooms, setRooms] = useState<any[]>([]);
  const { addToast } = useToast();

  useEffect(() => {
    api.get('/room-map/', { params: { date } }).then((r) => setRooms(r.data)).catch((e) => addToast('error', errorText(e)));
  }, [date]);

  return (
    <div>
      <h1 style={{ marginBottom: '1rem' }}>{t('Room map')}</h1>
      <input className="form-input" type="date" value={date} onChange={(e) => setDate(e.target.value)} style={{ maxWidth: 220 }} />
      <div style={{ display: 'flex', gap: '1rem', margin: '1rem 0' }}>
        {Object.entries(colors).map(([state, color]) => <span key={state} style={{ borderLeft: `4px solid ${color}`, paddingLeft: '0.5rem', textTransform: 'capitalize' }}>{t(state)}</span>)}
      </div>
      {[...new Set(rooms.map((r) => r.floor))].map((floor) => (
        <div key={floor}>
          <h3>{t('Floor')} {floor}</h3>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.75rem', margin: '0.5rem 0 1rem' }}>
            {rooms.filter((r) => r.floor === floor).map((r) => (
              <div key={r.id} className="stat" style={{ borderTop: `3px solid ${colors[r.state]}`, padding: '0.85rem 1rem', minWidth: 132 }}>
                <strong>{r.room_number}</strong>
                <div>{r.room_type}</div>
                <small style={{ color: colors[r.state] }}>{t(r.state)}</small>
              </div>
            ))}
          </div>
        </div>
      ))}
    </div>
  );
};

export default RoomMap;
