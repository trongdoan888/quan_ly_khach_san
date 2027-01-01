import React, { useState, useEffect } from 'react';
import { t } from '../i18n';
import { SOURCES } from './resources';
import api from '../services/api';
import { reservationService, Reservation, BookingStatus } from '../services/reservationService';
import { customerService, Customer } from '../services/customerService';
import { roomService, Room } from '../services/roomService';
import { useToast } from '../contexts/ToastContext';
import { useAuth } from '../contexts/AuthContext';
import { errorText } from './Resource';
import { useSearchParams } from 'react-router-dom';
import { can } from '../services/can';

const NEXT: Partial<Record<BookingStatus, [BookingStatus, string][]>> = {
  pending: [['confirmed', 'Confirm'], ['cancelled', 'Cancel']],
  confirmed: [['checked_in', 'Check in'], ['no_show', 'No show'], ['cancelled', 'Cancel']],
  checked_in: [['checked_out', 'Check out']],
};

const Reservations: React.FC = () => {
  const [reservations, setReservations] = useState<Reservation[]>([]);
  const [customers, setCustomers] = useState<Customer[]>([]);
  const [rooms, setRooms] = useState<Room[]>([]);
  const [loading, setLoading] = useState(true);
  const [showModal, setShowModal] = useState(false);
  const [editingReservation, setEditingReservation] = useState<Reservation | null>(null);
  const [filters, setFilters] = useState({
    status: '',
    customer: '',
    room: '',
    source: '',
    arrival: '',
  });
  const [params] = useSearchParams();
  const { addToast } = useToast();
  const { user } = useAuth();
  const canEdit = can(user, 'reservations', true);
  const approver = user?.role === 'admin' || user?.role === 'fom';

  const [formData, setFormData] = useState({
    customer: '',
    room: 0,
    check_in_date: '',
    check_out_date: '',
    number_of_guests: 1,
    booking_status: 'pending' as BookingStatus,
    source: 'walk_in',
    contract: null as number | null,
    extra_adults: 0,
    extra_children: 0,
    extra_beds: 0,
    airport_transfer: '',
  });
  const [contracts, setContracts] = useState<any[]>([]);
  const [search, setSearch] = useState(params.get('search') || '');
  const emptyGuest = { full_name: '', email: '', phone: '', address: '', government_id_number: '' };
  const [guest, setGuest] = useState<typeof emptyGuest | null>(null);

  useEffect(() => {
    // links from the room map and the customer list arrive with ?search= or ?customer=
    const linked = Object.fromEntries(params);
    fetchReservations(linked);
    fetchCustomers();
    if (canEdit) {
      fetchRooms();
      api.get('/contracts/').then((res) => setContracts(res.data.filter((c: any) => c.status === 'active'))).catch(() => {});
    }
  }, []);

  const fetchReservations = async (query?: Record<string, string>) => {
    try {
      setLoading(true);
      const data = await reservationService.getReservations(query);
      setReservations(data.results);
    } catch (error) {
      addToast('error', t('Failed to load reservations'));
    } finally {
      setLoading(false);
    }
  };

  const fetchCustomers = async () => {
    try {
      const data = await customerService.getCustomers();
      setCustomers(data.results);
    } catch (error) {
      addToast('error', t('Failed to load customers'));
    }
  };

  const fetchRooms = async () => {
    try {
      const data = await roomService.getRooms();
      setRooms(Array.isArray(data) ? data : data.results);
    } catch (error) {
      addToast('error', t('Failed to load rooms'));
    }
  };

  const handleFilter = async () => {
    try {
      setLoading(true);
      const params: any = {};
      if (filters.status) params.booking_status = filters.status;
      if (filters.customer) params.customer = filters.customer;
      if (filters.room) params.room = filters.room;
      if (filters.source) params.source = filters.source;
      if (filters.arrival) params.check_in_date = filters.arrival;
      if (search) params.search = search;
      
      const data = await reservationService.getReservations(params);
      setReservations(data.results);
    } catch (error) {
      addToast('error', t('Failed to filter reservations'));
    } finally {
      setLoading(false);
    }
  };

  const handleClearFilters = () => {
    setFilters({ status: '', customer: '', room: '', source: '', arrival: '' });
    setSearch('');
    fetchReservations();
  };

  const handleEdit = (reservation: Reservation) => {
    setEditingReservation(reservation);
    setFormData({
      customer: reservation.customer,
      room: reservation.room,
      check_in_date: reservation.check_in_date,
      check_out_date: reservation.check_out_date,
      number_of_guests: reservation.number_of_guests,
      booking_status: reservation.booking_status,
      source: reservation.source,
      contract: reservation.contract,
      extra_adults: reservation.extra_adults,
      extra_children: reservation.extra_children,
      extra_beds: reservation.extra_beds,
      airport_transfer: reservation.airport_transfer,
    });
    setShowModal(true);
  };

  const handleDelete = async (reservation_number: string) => {
    if (!confirm(t('Are you sure you want to delete this reservation?'))) return;
    
    try {
      await reservationService.deleteReservation(reservation_number);
      addToast('success', t('Reservation deleted successfully'));
      fetchReservations();
    } catch (error: any) {
      if (error.response?.status === 403) {
        addToast('error', t('Only admins can delete reservations'));
      } else {
        addToast('error', t('Failed to delete reservation'));
      }
    }
  };

  const requestApproval = async (reservation: Reservation, kind: 'cancel' | 'discount') => {
    const amount = kind === 'discount' ? window.prompt(t('New total price')) : undefined;
    if (amount === null) return;
    const reason = window.prompt(t('reason'));
    if (!reason) return;
    try {
      await api.post('/approvals/', { kind, target: reservation.reservation_number, reason, amount });
      addToast('success', t('Sent for approval'));
    } catch (error: any) {
      addToast('error', errorText(error));
    }
  };

  const changeStatus = async (reservation: Reservation, booking_status: BookingStatus) => {
    const extra: Record<string, string> = {};
    if (booking_status === 'cancelled' || booking_status === 'no_show') {
      const fee = reservation.cancel_fee_if_cancelled;
      if (booking_status === 'cancelled') {
        const reason = window.prompt(`${t('Cancellation fee')}: ${fee}. ${t('reason')}:`);
        if (!reason) return;
        extra.cancel_reason = reason;
      } else if (!confirm(t('Mark as no-show?'))) return;
    }
    if (booking_status === 'confirmed' && Number(reservation.paid) <= 0
      && !confirm(t('No deposit has been recorded. Confirm anyway?'))) return;
    try {
      await reservationService.updateReservation(reservation.reservation_number, {
        customer: reservation.customer, room: reservation.room, check_in_date: reservation.check_in_date,
        check_out_date: reservation.check_out_date, number_of_guests: reservation.number_of_guests, booking_status, ...extra,
      });
      addToast('success', `${t('Booking updated')}: ${t(booking_status)}`);
      fetchReservations();
    } catch (error: any) {
      addToast('error', errorText(error));
    }
  };

  const saveGuest = async () => {
    try {
      const created = await customerService.createCustomer(guest!);
      setCustomers([...customers, created]);
      setFormData({ ...formData, customer: created.customer_id });
      setGuest(null);
      addToast('success', t('Customer created'));
    } catch (error: any) {
      addToast('error', errorText(error));
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      if (editingReservation) {
        await reservationService.updateReservation(editingReservation.reservation_number, formData);
        addToast('success', t('Reservation updated successfully'));
      } else {
        await reservationService.createReservation(formData);
        addToast('success', t('Reservation created successfully'));
      }
      setShowModal(false);
      setEditingReservation(null);
      fetchReservations();
    } catch (error: any) {
      if (error.response?.status === 403) {
        addToast('error', errorText(error));
      } else {
        const errors = error.response?.data;
        if (typeof errors === 'object') {
          Object.entries(errors).forEach(([field, messages]) => {
            addToast('error', `${field}: ${Array.isArray(messages) ? messages.join(', ') : messages}`);
          });
        } else {
          addToast('error', t('Failed to save reservation'));
        }
      }
    }
  };

  const getStatusBadge = (status: string) => {
    const colors = {
      pending: 'badge-warning',
      confirmed: 'badge-success',
      cancelled: 'badge-error',
      checked_in: 'badge-info',
      checked_out: 'badge-info',
      no_show: 'badge-error',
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

  return (
    <div>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '2rem' }}>
        <div>
          <h1 style={{ marginBottom: '0.5rem' }}>{t('Reservations')}</h1>
          <p style={{ color: '#6B7280' }}>{t('Manage hotel reservations')}</p>
        </div>
        {canEdit && (<button className="btn btn-primary" onClick={() => setShowModal(true)}>
          {t('New Reservation')}
        </button>)}
      </div>

      <input className="form-input" style={{ marginBottom: '1rem' }} value={search}
        placeholder={t('Search number, guest, phone, room, OTA id — press Enter')}
        onChange={(e) => setSearch(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && handleFilter()} />

      {/* Filters */}
      <div className="card" style={{ marginBottom: '1.5rem' }}>
        <div className="card-body">
          <div className="grid grid-cols-4" style={{ gap: '1rem', alignItems: 'end' }}>
            <div className="form-group" style={{ marginBottom: 0 }}>
              <label className="form-label">{t('Status')}</label>
              <select
                className="form-select"
                value={filters.status}
                onChange={(e) => setFilters({ ...filters, status: e.target.value })}
              >
                <option value="">{t('All Status')}</option>
                <option value="pending">{t('Pending')}</option>
                <option value="confirmed">{t('Confirmed')}</option>
                <option value="checked_in">{t('Checked in')}</option>
                <option value="checked_out">{t('Checked out')}</option>
                <option value="cancelled">{t('Cancelled')}</option>
                <option value="no_show">{t('No show')}</option>
              </select>
            </div>
            <div className="form-group" style={{ marginBottom: 0 }}>
              <label className="form-label">{t('Customer')}</label>
              <select
                className="form-select"
                value={filters.customer}
                onChange={(e) => setFilters({ ...filters, customer: e.target.value })}
              >
                <option value="">{t('All Customers')}</option>
                {customers.map((customer) => (
                  <option key={customer.customer_id} value={customer.customer_id}>
                    {customer.full_name}
                  </option>
                ))}
              </select>
            </div>
            <div className="form-group" style={{ marginBottom: 0 }}>
              <label className="form-label">{t('Room')}</label>
              <select
                className="form-select"
                value={filters.room}
                onChange={(e) => setFilters({ ...filters, room: e.target.value })}
              >
                <option value="">{t('All Rooms')}</option>
                {rooms.map((room) => (
                  <option key={room.id} value={room.id}>
                    {room.room_number}
                  </option>
                ))}
              </select>
            </div>
            <div className="form-group" style={{ marginBottom: 0 }}>
              <label className="form-label">{t('Source')}</label>
              <select className="form-select" value={filters.source} onChange={(e) => setFilters({ ...filters, source: e.target.value })}>
                <option value="">{t('All sources')}</option>
                {SOURCES.map((s) => <option key={s} value={s}>{t(s)}</option>)}
              </select>
            </div>
            <div className="form-group" style={{ marginBottom: 0 }}>
              <label className="form-label">{t('Check-in Date')}</label>
              <input type="date" className="form-input" value={filters.arrival} onChange={(e) => setFilters({ ...filters, arrival: e.target.value })} />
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

      {/* Reservations Table */}
      <div className="card">
        <div className="table-container">
          <table className="table">
            <thead>
              <tr>
                <th>{t('Reservation #')}</th>
                <th>{t('Customer')}</th>
                <th>{t('Room')}</th>
                <th>{t('Check-in')}</th>
                <th>{t('Check-out')}</th>
                <th>{t('Guests')}</th>
                <th>{t('Status')}</th>
                <th>{t('Source')}</th>
                <th>{t('Total')}</th>
                <th>{t('Balance')}</th>
                <th>{t('Actions')}</th>
              </tr>
            </thead>
            <tbody>
              {reservations.length === 0 ? (
                <tr>
                  <td colSpan={11} style={{ textAlign: 'center', padding: '2rem' }}>
                    <div className="empty-state">
                      <div className="empty-state-icon">📅</div>
                      <div className="empty-state-text">{t('No reservations found')}</div>
                      <div className="empty-state-subtext">{t('Try adjusting your filters or create a new reservation')}</div>
                    </div>
                  </td>
                </tr>
              ) : (
                reservations.map((reservation) => (
                  <tr key={reservation.reservation_number}>
                    <td style={{ fontWeight: 600 }}>{reservation.reservation_number}</td>
                    <td>{reservation.customer_name}</td>
                    <td>{reservation.room_number}</td>
                    <td>{new Date(reservation.check_in_date).toLocaleDateString()}</td>
                    <td>{new Date(reservation.check_out_date).toLocaleDateString()}</td>
                    <td>{reservation.number_of_guests}</td>
                    <td>{getStatusBadge(reservation.booking_status)}</td>
                    <td>{t(reservation.source)}</td>
                    <td>{reservation.total_price}{Number(reservation.surcharge) > 0 && <small> + {reservation.surcharge}</small>}</td>
                    <td>{reservation.balance}</td>
                    <td>
                      <div style={{ display: canEdit ? 'flex' : 'none', gap: '0.5rem', flexWrap: 'wrap' }}>
                        {NEXT[reservation.booking_status]?.map(([status, label], index) => (
                          <button key={status} className={`btn btn-sm ${index === 0 ? 'btn-primary' : 'btn-secondary'}`} onClick={() => changeStatus(reservation, status)}>
                            {t(label)}
                          </button>
                        ))}
                        {reservation.booking_status === 'checked_in' && (approver
                          ? <button className="btn btn-sm btn-secondary" onClick={() => changeStatus(reservation, 'cancelled')}>{t('Cancel')}</button>
                          : <button className="btn btn-sm btn-secondary" onClick={() => requestApproval(reservation, 'cancel')}>{t('Request cancellation')}</button>)}
                        {!approver && ['pending', 'confirmed', 'checked_in'].includes(reservation.booking_status) && (
                          <button className="btn btn-sm btn-secondary" onClick={() => requestApproval(reservation, 'discount')}>{t('Request discount')}</button>
                        )}
                        <button
                          className="btn btn-sm btn-secondary"
                          onClick={() => handleEdit(reservation)}
                        >
                          {t('Edit')}
                        </button>
                        <button
                          className="btn btn-sm btn-danger"
                          onClick={() => handleDelete(reservation.reservation_number)}
                        >
                          {t('Delete')}
                        </button>
                      </div>
                    </td>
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
          <div className="modal" onClick={(e) => e.stopPropagation()} style={{ maxWidth: '600px' }}>
            <div className="modal-header">
              <h3>{editingReservation ? t('Edit Reservation') : t('New Reservation')}</h3>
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
                  <label className="form-label">{t('Customer')}</label>
                  <select
                    className="form-select"
                    value={formData.customer}
                    onChange={(e) => setFormData({ ...formData, customer: e.target.value })}
                    required
                  >
                    <option value="">{t('Select customer')}</option>
                    {customers.map((customer) => (
                      <option key={customer.customer_id} value={customer.customer_id}>
                        {customer.full_name} ({customer.customer_id})
                      </option>
                    ))}
                  </select>
                  <button type="button" className="btn btn-sm btn-secondary" style={{ marginTop: '0.5rem' }}
                    onClick={() => setGuest(guest ? null : emptyGuest)}>
                    {guest ? t('Cancel new customer') : t('New customer')}
                  </button>
                </div>
                {guest && (
                  <div className="form-group">
                    {([['full_name', 'Guest name'], ['email', 'Guest email'], ['phone', 'Guest phone'],
                      ['address', 'Guest address'], ['government_id_number', 'Guest ID / passport']] as const).map(([key, label]) => (
                      <input key={key} className="form-input" placeholder={t(label)} style={{ marginBottom: '0.5rem' }}
                        value={guest[key]} onChange={(e) => setGuest({ ...guest, [key]: e.target.value })}
                        onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); saveGuest(); } }} />
                    ))}
                    <button type="button" className="btn btn-sm btn-primary" onClick={saveGuest}>{t('Save customer')}</button>
                  </div>
                )}
                <div className="form-group">
                  <label className="form-label">{t('Room')}</label>
                  <select
                    className="form-select"
                    value={formData.room}
                    onChange={(e) => setFormData({ ...formData, room: parseInt(e.target.value) })}
                    required
                  >
                    <option value="">{t('Select room')}</option>
                    {rooms.filter(r => r.status !== 'maintenance').map((room) => (
                      <option key={room.id} value={room.id}>
                        {room.room_number} - {room.room_type_name} (${room.price_per_night}/{t('night')}, {t('Capacity')}: {room.capacity})
                      </option>
                    ))}
                  </select>
                </div>
                <div className="grid grid-cols-2" style={{ gap: '1rem' }}>
                  <div className="form-group">
                    <label className="form-label">{t('Check-in Date')}</label>
                    <input
                      type="date"
                      className="form-input"
                      value={formData.check_in_date}
                      onChange={(e) => setFormData({ ...formData, check_in_date: e.target.value })}
                      required
                    />
                  </div>
                  <div className="form-group">
                    <label className="form-label">{t('Check-out Date')}</label>
                    <input
                      type="date"
                      className="form-input"
                      value={formData.check_out_date}
                      onChange={(e) => setFormData({ ...formData, check_out_date: e.target.value })}
                      required
                    />
                  </div>
                </div>
                <div className="form-group">
                  <label className="form-label">{t('Number of Guests')}</label>
                  <input
                    type="number"
                    className="form-input"
                    value={formData.number_of_guests}
                    onChange={(e) => setFormData({ ...formData, number_of_guests: parseInt(e.target.value) })}
                    required
                    min="1"
                  />
                </div>
                <div className="grid grid-cols-4" style={{ gap: '1rem' }}>
                  {([['extra_adults', 'Extra adults'], ['extra_children', 'Extra children'], ['extra_beds', 'Extra beds']] as const).map(([key, label]) => (
                    <div className="form-group" key={key}>
                      <label className="form-label">{t(label)}</label>
                      <input type="number" min="0" className="form-input" value={formData[key]} onChange={(e) => setFormData({ ...formData, [key]: Number(e.target.value) })} />
                    </div>
                  ))}
                  <div className="form-group">
                    <label className="form-label">{t('Airport transfer')}</label>
                    <select className="form-select" value={formData.airport_transfer} onChange={(e) => setFormData({ ...formData, airport_transfer: e.target.value })}>
                      <option value="">{t('None')}</option>
                      {['pickup4', 'dropoff4', 'pickup7', 'dropoff7'].map((v) => <option key={v} value={v}>{t(v)}</option>)}
                    </select>
                  </div>
                </div>
                <div className="grid grid-cols-2" style={{ gap: '1rem' }}>
                  <div className="form-group">
                    <label className="form-label">{t('Source')}</label>
                    <select className="form-select" value={formData.source} onChange={(e) => setFormData({ ...formData, source: e.target.value })}>
                      {SOURCES.map((s) => <option key={s} value={s}>{t(s)}</option>)}
                    </select>
                  </div>
                  <div className="form-group">
                    <label className="form-label">{t('Partner contract')}</label>
                    <select className="form-select" value={formData.contract ?? ''} onChange={(e) => setFormData({ ...formData, contract: e.target.value ? Number(e.target.value) : null })}>
                      <option value="">{t('None')}</option>
                      {contracts.map((c) => <option key={c.id} value={c.id}>{c.partner}</option>)}
                    </select>
                  </div>
                </div>
                <div className="form-group">
                  <label className="form-label">{t('Booking Status')}</label>
                  <select
                    className="form-select"
                    value={formData.booking_status}
                    onChange={(e) => setFormData({ ...formData, booking_status: e.target.value as any })}
                    required
                  >
                    <option value="pending">{t('Pending')}</option>
                    <option value="confirmed">{t('Confirmed')}</option>
                    <option value="checked_in">{t('Checked in')}</option>
                    <option value="checked_out">{t('Checked out')}</option>
                    <option value="cancelled">{t('Cancelled')}</option>
                    <option value="no_show">{t('No show')}</option>
                  </select>
                </div>
              </div>
              <div className="modal-footer">
                <button type="button" className="btn btn-secondary" onClick={() => setShowModal(false)}>
                  {t('Cancel')}
                </button>
                <button type="submit" className="btn btn-primary">
                  {editingReservation ? t('Update Reservation') : t('Create Reservation')}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};

export default Reservations;
