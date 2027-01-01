import React, { useState, useEffect } from 'react';
import { t } from '../i18n';
import { roomService, Room, RoomType } from '../services/roomService';
import { useToast } from '../contexts/ToastContext';
import { useAuth } from '../contexts/AuthContext';
import { can } from '../services/can';

const Rooms: React.FC = () => {
  
  const [rooms, setRooms] = useState<Room[]>([]);
  const [roomTypes, setRoomTypes] = useState<RoomType[]>([]);
  const [loading, setLoading] = useState(true);
  const [showModal, setShowModal] = useState(false);
  const [editingRoom, setEditingRoom] = useState<Room | null>(null);
  const [filters, setFilters] = useState({
    room_type: '',
    status: '',
    search: '',
  });
  const { addToast } = useToast();
  const { user } = useAuth();
  const isAdmin = can(user, 'resources', true);


  const [formData, setFormData] = useState({
    room_number: '',
    room_type: 0,
    floor: 1,
    capacity: 2,
    price_per_night: 100,
    status: 'available' as Room['status'],
    description: '',
  });

  useEffect(() => {
    const loadData = async () => {
      try {
        await Promise.all([fetchRooms(), fetchRoomTypes()]);
      } catch (error) {
        console.error('Error loading initial data:', error);
      }
    };
    loadData();
  }, []);

  const fetchRooms = async () => {
    try {
      setLoading(true);
      const response = await roomService.getRooms();
      
      // Handle different response structures
      if (Array.isArray(response)) {
        setRooms(response);
      } else if (response && typeof response === 'object' && 'results' in response) {
        setRooms((response as any).results);
      } else {
        console.warn('Unexpected data structure:', response);
        setRooms([]);
      }
    } catch (error: any) {
      console.error('Failed to load rooms:', error);
      console.error('Error details:', error.response?.data || error.message);
      addToast('error', `${t('Failed to load rooms')}: ${error.message || 'Unknown error'}`);
      setRooms([]); // Set empty array on error to prevent blank screen
    } finally {
      setLoading(false);
    }
  };

  const fetchRoomTypes = async () => {
    try {
      const response = await roomService.getRoomTypes();
      
      // Handle both array and paginated response
      if (Array.isArray(response)) {
        setRoomTypes(response);
      } else if (response && typeof response === 'object' && 'results' in response) {
        setRoomTypes((response as any).results);
      } else {
        console.warn('Room types response structure:', response);
        setRoomTypes([]);
      }
    } catch (error: any) {
      console.error('Failed to load room types:', error);
      console.error('Error details:', error.response?.data || error.message);
      addToast('error', `${t('Failed to load room types')}: ${error.message || 'Unknown error'}`);
      setRoomTypes([]); // Set empty array on error
    }
  };

  const handleFilter = async () => {
    try {
      setLoading(true);
      const params: any = {};
      if (filters.room_type) params.room_type = filters.room_type;
      if (filters.status) params.status = filters.status;
      if (filters.search) params.search = filters.search;
      
      const data = await roomService.getRooms(params);
      // Handle different response structures
      if (Array.isArray(data)) {
        setRooms(data);
      } else if (data && typeof data === 'object' && 'results' in data) {
        setRooms((data as any).results);
      } else {
        setRooms([]);
      }
    } catch (error) {
      console.error('Filter error:', error);
      addToast('error', t('Failed to filter rooms'));
    } finally {
      setLoading(false);
    }
  };

  const handleClearFilters = () => {
    setFilters({ room_type: '', status: '', search: '' });
    fetchRooms();
  };

  const handleEdit = (room: Room) => {
    setEditingRoom(room);
    setFormData({
      room_number: room.room_number,
      room_type: typeof room.room_type === 'number' ? room.room_type : Number(room.room_type),
      floor: room.floor,
      capacity: room.capacity,
      price_per_night: parseFloat(room.price_per_night as string),
      status: room.status,
      description: room.description,
    });
    setShowModal(true);
  };

  const handleDelete = async (id: number) => {
    if (!confirm(t('Are you sure you want to delete this room?'))) return;
    
    try {
      await roomService.deleteRoom(id);
      addToast('success', t('Room deleted successfully'));
      fetchRooms();
    } catch (error: any) {
      if (error.response?.status === 403) {
        addToast('error', t('Only admins can delete rooms'));
      } else {
        addToast('error', t('Failed to delete room'));
      }
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const submitData = {
        ...formData,
        room_type: Number(formData.room_type),
      };
      
      if (editingRoom) {
        await roomService.updateRoom(editingRoom.id, submitData);
        addToast('success', t('Room updated successfully'));
      } else {
        await roomService.createRoom(submitData);
        addToast('success', t('Room created successfully'));
      }
      setShowModal(false);
      setEditingRoom(null);
      fetchRooms();
    } catch (error: any) {
      if (error.response?.status === 403) {
        addToast('error', t('Only admins can create or update rooms'));
      } else {
        const errors = error.response?.data;
        if (typeof errors === 'object') {
          Object.entries(errors).forEach(([field, messages]) => {
            addToast('error', `${field}: ${Array.isArray(messages) ? messages.join(', ') : messages}`);
          });
        } else {
          addToast('error', t('Failed to save room'));
        }
      }
    }
  };

  const getStatusBadge = (status: string) => {
    const colors = {
      available: 'badge-success',
      occupied: 'badge-warning',
      maintenance: 'badge-error',
    };
    return <span className={`badge ${colors[status as keyof typeof colors]}`}>{t(status)}</span>;
  };

  if (loading) {
    return (
      <div style={{ display: 'flex', justifyContent: 'center', alignItems: 'center', height: '400px' }}>
        <div className="spinner"></div>
      </div>
    );
  }

  // Ensure we always have valid data
  const finalRooms = Array.isArray(rooms) ? rooms : [];
  const finalRoomTypes = Array.isArray(roomTypes) ? roomTypes : [];

  try {
    return (
      <div>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '2rem' }}>
          <div>
            <h1 style={{ marginBottom: '0.5rem', color: '#0F172A' }}>{t('Rooms')}</h1>
            <p style={{ color: '#6B7280' }}>{t('Manage your hotel rooms')}</p>
          </div>
          {isAdmin && (
            <button className="btn btn-primary" onClick={() => setShowModal(true)}>
              {t('Add Room')}
            </button>
          )}
        </div>

      {/* Filters */}
      <div className="card" style={{ marginBottom: '1.5rem' }}>
        <div className="card-body">
          <div className="grid grid-cols-4" style={{ gap: '1rem', alignItems: 'end' }}>
            <div className="form-group" style={{ marginBottom: 0 }}>
              <label className="form-label">{t('Room Type')}</label>
              <select
                className="form-select"
                value={filters.room_type}
                onChange={(e) => setFilters({ ...filters, room_type: e.target.value })}
              >
                <option value="">{t('All Types')}</option>
                {finalRoomTypes.length > 0 ? (
                  finalRoomTypes.map((type) => (
                    <option key={type.id} value={type.id}>
                      {type.name}
                    </option>
                  ))
                ) : (
                  <option disabled>{t('Loading room types...')}</option>
                )}
              </select>
            </div>
            <div className="form-group" style={{ marginBottom: 0 }}>
              <label className="form-label">{t('Status')}</label>
              <select
                className="form-select"
                value={filters.status}
                onChange={(e) => setFilters({ ...filters, status: e.target.value })}
              >
                <option value="">{t('All Status')}</option>
                <option value="available">{t('Available')}</option>
                <option value="occupied">{t('Occupied')}</option>
                <option value="maintenance">{t('Maintenance')}</option>
                <option value="dirty">{t('dirty')}</option>
                <option value="cleaning">{t('cleaning')}</option>
              </select>
            </div>
            <div className="form-group" style={{ marginBottom: 0 }}>
              <label className="form-label">{t('Search')}</label>
              <input
                type="text"
                className="form-input"
                placeholder={t('Room number...')}
                value={filters.search}
                onChange={(e) => setFilters({ ...filters, search: e.target.value })}
              />
            </div>
            <div style={{ display: 'flex', gap: '0.5rem' }}>
              <button className="btn btn-primary" onClick={handleFilter}>
                {t('Filter')}
              </button>
              <button className="btn btn-secondary" onClick={handleClearFilters}>
                {t('Clear')}
              </button>
            </div>
          </div>
        </div>
      </div>

      {/* Rooms Table */}
      <div className="card">
        <div className="table-container">
          <table className="table">
            <thead>
              <tr>
                <th>{t('Room Number')}</th>
                <th>{t('Type')}</th>
                <th>{t('Floor')}</th>
                <th>{t('Capacity')}</th>
                <th>{t('Price/Night')}</th>
                <th>{t('Status')}</th>
                {isAdmin && <th>{t('Actions')}</th>}
              </tr>
            </thead>
            <tbody>
              {finalRooms.length === 0 ? (
                <tr>
                  <td colSpan={isAdmin ? 7 : 6} style={{ textAlign: 'center', padding: '2rem' }}>
                    <div className="empty-state">
                      <div className="empty-state-icon">🏠</div>
                      <div className="empty-state-text">{t('No rooms found')}</div>
                      <div className="empty-state-subtext">{t('Try adjusting your filters or add a new room')}</div>
                    </div>
                  </td>
                </tr>
              ) : (
                finalRooms.map((room) => (
                  <tr key={room.id}>
                    <td style={{ fontWeight: 600 }}>{room.room_number}</td>
                    <td>{room.room_type_name}</td>
                    <td>{room.floor}</td>
                    <td>{room.capacity} {t('guests')}</td>
                    <td>${parseFloat(room.price_per_night as string).toFixed(2)}</td>
                    <td>{getStatusBadge(room.status)}</td>
                    {isAdmin && (
                      <td>
                        <div style={{ display: 'flex', gap: '0.5rem' }}>
                          <button
                            className="btn btn-sm btn-secondary"
                            onClick={() => handleEdit(room)}
                          >
                            {t('Edit')}
                          </button>
                          <button
                            className="btn btn-sm btn-danger"
                            onClick={() => handleDelete(room.id)}
                          >
                            {t('Delete')}
                          </button>
                        </div>
                      </td>
                    )}
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Modal */}
      {showModal && (
        <div className="modal-overlay" onClick={() => setShowModal(false)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <div className="modal-header">
              <h3>{editingRoom ? t('Edit Room') : t('Add New Room')}</h3>
              <button
                onClick={() => setShowModal(false)}
                style={{ background: 'none', border: 'none', fontSize: '1.5rem', cursor: 'pointer' }}
              >
                ×
              </button>
            </div>
            <form onSubmit={handleSubmit}>
              <div className="modal-body">
                <div className="form-group">
                  <label className="form-label">{t('Room Number')}</label>
                  <input
                    type="text"
                    className="form-input"
                    value={formData.room_number}
                    onChange={(e) => setFormData({ ...formData, room_number: e.target.value })}
                    required
                  />
                </div>
                <div className="form-group">
                  <label className="form-label">{t('Room Type')}</label>
                  <select
                    className="form-select"
                    value={formData.room_type}
                    onChange={(e) => setFormData({ ...formData, room_type: Number(e.target.value) })}
                    required
                  >
                    <option value="">{t('Select type')}</option>
                    {finalRoomTypes.length > 0 ? (
                      finalRoomTypes.map((type) => (
                        <option key={type.id} value={type.id}>
                          {type.name} (${parseFloat(type.base_price as string).toFixed(2)}/{t('night')})
                        </option>
                      ))
                    ) : (
                      <option disabled>{t('Loading room types...')}</option>
                    )}
                  </select>
                </div>
                <div className="grid grid-cols-2" style={{ gap: '1rem' }}>
                  <div className="form-group">
                    <label className="form-label">{t('Floor')}</label>
                    <input
                      type="number"
                      className="form-input"
                      value={formData.floor}
                      onChange={(e) => setFormData({ ...formData, floor: parseInt(e.target.value) })}
                      required
                      min="1"
                    />
                  </div>
                  <div className="form-group">
                    <label className="form-label">{t('Capacity')}</label>
                    <input
                      type="number"
                      className="form-input"
                      value={formData.capacity}
                      onChange={(e) => setFormData({ ...formData, capacity: parseInt(e.target.value) })}
                      required
                      min="1"
                    />
                  </div>
                </div>
                <div className="form-group">
                  <label className="form-label">{t('Price Per Night ($)')}</label>
                  <input
                    type="number"
                    className="form-input"
                    value={formData.price_per_night}
                    onChange={(e) => setFormData({ ...formData, price_per_night: parseFloat(e.target.value) })}
                    required
                    min="0"
                    step="0.01"
                  />
                </div>
                <div className="form-group">
                  <label className="form-label">{t('Status')}</label>
                  <select
                    className="form-select"
                    value={formData.status}
                    onChange={(e) => setFormData({ ...formData, status: e.target.value as any })}
                    required
                  >
                    <option value="available">{t('Available')}</option>
                    <option value="occupied">{t('Occupied')}</option>
                    <option value="maintenance">{t('Maintenance')}</option>
                <option value="dirty">{t('dirty')}</option>
                <option value="cleaning">{t('cleaning')}</option>
                  </select>
                </div>
                <div className="form-group">
                  <label className="form-label">{t('Description')}</label>
                  <textarea
                    className="form-textarea"
                    value={formData.description}
                    onChange={(e) => setFormData({ ...formData, description: e.target.value })}
                    rows={3}
                  />
                </div>
              </div>
              <div className="modal-footer">
                <button type="button" className="btn btn-secondary" onClick={() => setShowModal(false)}>
                  {t('Cancel')}
                </button>
                <button type="submit" className="btn btn-primary">
                  {editingRoom ? t('Update Room') : t('Create Room')}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
  } catch (error) {
    console.error('Error rendering Rooms page:', error);
    return (
      <div style={{ padding: '2rem', textAlign: 'center' }}>
        <h2 style={{ color: '#EF4444' }}>{t('Error loading rooms')}</h2>
        <p style={{ color: '#6B7280' }}>{t('Please check the console for details')}</p>
      </div>
    );
  }
};

export default Rooms;
