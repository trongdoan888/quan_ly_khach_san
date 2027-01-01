import React, { useEffect, useState } from 'react';
import api from '../services/api';
import { useToast } from '../contexts/ToastContext';
import { errorText } from './Resource';

const colors: Record<string, string> = { available: '#DCFCE7', booked: '#FEF9C3', occupied: '#FEE2E2', blocked: '#E5E7EB' };

const RoomMap: React.FC = () => {
  const [date, setDate] = useState(new Date().toLocaleDateString('sv-SE'));
  const [rooms, setRooms] = useState<any[]>([]);
  const { addToast } = useToast();

  useEffect(() => {
    api.get('/room-map/', { params: { date } }).then((r) => setRooms(r.data)).catch((e) => addToast('error', errorText(e)));
  }, [date]);

  return (
    <div>
      <h1 style={{ marginBottom: '1rem' }}>Room map</h1>
      <input className="form-input" type="date" value={date} onChange={(e) => setDate(e.target.value)} style={{ maxWidth: 220 }} />
      <div style={{ display: 'flex', gap: '1rem', margin: '1rem 0' }}>
        {Object.entries(colors).map(([state, color]) => <span key={state} style={{ background: color, padding: '0.25rem 0.75rem' }}>{state}</span>)}
      </div>
      {[...new Set(rooms.map((r) => r.floor))].map((floor) => (
        <div key={floor}>
          <h3>Floor {floor}</h3>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.75rem', margin: '0.5rem 0 1rem' }}>
            {rooms.filter((r) => r.floor === floor).map((r) => (
              <div key={r.id} style={{ background: colors[r.state], borderRadius: 8, padding: '0.75rem', minWidth: 120 }}>
                <strong>{r.room_number}</strong>
                <div>{r.room_type}</div>
                <small>{r.state}</small>
              </div>
            ))}
          </div>
        </div>
      ))}
    </div>
  );
};

export default RoomMap;
