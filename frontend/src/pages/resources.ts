export interface Field {
  name: string;
  label: string;
  type?: 'text' | 'number' | 'date' | 'password' | 'email' | 'checkbox' | 'json';
  options?: string[];
  from?: { endpoint: string; label: string; value?: string };
  optional?: boolean;
}

export interface ResourceConfig {
  path: string;
  endpoint: string;
  title: string;
  menu: string;
  read: string[]; // admin is always allowed
  write?: string[];
  columns: string[];
  fields?: Field[];
  defaults?: Record<string, any>;
  editable?: boolean;
  removable?: boolean;
  toolbar?: { label: string; path: string };
  actions?: { label: string; path: string; roles?: string[]; when?: (row: any) => boolean }[];
}

export const SOURCES = ['booking_com', 'expedia', 'hotels_com', 'walk_in', 'phone', 'email', 'website', 'agent', 'other'];

const dates: Field[] = [
  { name: 'start_date', label: 'Start date', type: 'date' },
  { name: 'end_date', label: 'End date', type: 'date' },
];
const roomType: Field = { name: 'room_type', label: 'Room type', from: { endpoint: 'rooms/types', label: 'name' } };

export const resources: ResourceConfig[] = [
  {
    path: 'blockages', endpoint: 'blockages', title: 'Room blockages', menu: '🚧',
    read: ['receptionist', 'fom', 'sale'], write: ['receptionist', 'fom'], editable: true, removable: true,
    columns: ['room', 'start_date', 'end_date', 'reason'],
    fields: [{ name: 'room', label: 'Room', from: { endpoint: 'room-map', label: 'room_number' } }, ...dates, { name: 'reason', label: 'Reason' }],
  },
  {
    path: 'conflicts', endpoint: 'conflicts', title: 'Booking conflicts', menu: '⚠️', read: ['fom'], write: ['fom'],
    columns: ['source', 'ota_booking_id', 'reason', 'ota_data', 'status', 'created_at'],
    actions: [
      { label: 'Accept OTA data', path: 'accept_ota', roles: ['fom'], when: (r) => r.status === 'manual_review' },
      { label: 'Keep ours', path: 'override', roles: ['fom'], when: (r) => r.status === 'manual_review' },
    ],
  },
  {
    path: 'contracts', endpoint: 'contracts', title: 'Partner contracts', menu: '🤝',
    read: ['receptionist', 'fom', 'sale', 'accountant'], write: ['fom', 'sale'], editable: true,
    columns: ['id', 'partner', 'start_date', 'end_date', 'commission_percent', 'status'],
    fields: [{ name: 'partner', label: 'Partner' }, ...dates,
      { name: 'commission_percent', label: 'Commission %', type: 'number' },
      { name: 'cancellation_terms', label: 'Cancellation terms', optional: true }],
    actions: [
      { label: 'Activate', path: 'activate', roles: ['fom', 'sale'], when: (r) => r.status === 'draft' },
      { label: 'Terminate', path: 'terminate', roles: ['fom', 'sale'], when: (r) => ['draft', 'active'].includes(r.status) },
    ],
  },
  {
    path: 'allotments', endpoint: 'allotments', title: 'Allotments', menu: '📦',
    read: ['receptionist', 'fom', 'sale', 'accountant'], write: ['fom', 'sale'], editable: true, removable: true,
    columns: ['contract', 'room_type', 'start_date', 'end_date', 'committed', 'used', 'remaining', 'cutoff_date', 'released'],
    fields: [{ name: 'contract', label: 'Contract', from: { endpoint: 'contracts', label: 'partner' } }, roomType, ...dates,
      { name: 'committed', label: 'Committed rooms', type: 'number' }, { name: 'cutoff_date', label: 'Cut-off date', type: 'date' }],
  },
  {
    path: 'payments', endpoint: 'payments', title: 'Payments & refunds', menu: '💳',
    read: ['receptionist', 'fom', 'accountant'], write: ['accountant'],
    columns: ['id', 'reservation', 'amount', 'method', 'status', 'refund_status', 'created_at'],
    fields: [{ name: 'reservation', label: 'Reservation number' }, { name: 'amount', label: 'Amount', type: 'number' },
      { name: 'method', label: 'Method', options: ['cash', 'bank_transfer', 'credit_card', 'ota_collect'] }],
    actions: [
      { label: 'Request refund', path: 'request_refund', roles: ['accountant'], when: (r) => r.status === 'completed' && r.refund_status !== 'requested' },
      { label: 'Approve', path: 'approve_refund', roles: ['fom'], when: (r) => r.refund_status === 'requested' },
      { label: 'Reject', path: 'reject_refund', roles: ['fom'], when: (r) => r.refund_status === 'requested' },
    ],
  },
  {
    path: 'invoices', endpoint: 'invoices', title: 'Invoices', menu: '🧾',
    read: ['fom', 'sale', 'accountant'], write: ['accountant'],
    columns: ['number', 'reservation', 'amount', 'vat_amount', 'is_vat_invoice', 'status', 'created_at'],
    fields: [{ name: 'reservation', label: 'Reservation number' }, { name: 'is_vat_invoice', label: 'VAT (red) invoice', type: 'checkbox', optional: true }],
    actions: [
      { label: 'Issue', path: 'issue', roles: ['accountant'], when: (r) => r.status === 'draft' },
      { label: 'Mark paid', path: 'pay', roles: ['accountant'], when: (r) => r.status === 'issued' },
      { label: 'Cancel', path: 'cancel', roles: ['accountant'], when: (r) => ['draft', 'issued'].includes(r.status) },
    ],
  },
  {
    path: 'commissions', endpoint: 'policies', title: 'Commission policies', menu: '％',
    read: ['fom', 'sale', 'accountant'], editable: true, removable: true,
    columns: ['source', 'percent', 'start_date', 'end_date'],
    fields: [{ name: 'source', label: 'Source', options: SOURCES }, { name: 'percent', label: 'Percent', type: 'number' }, ...dates],
  },
  {
    path: 'pricing', endpoint: 'prices', title: 'Dynamic prices', menu: '🏷️', read: [], editable: true, removable: true,
    columns: ['room_type', 'start_date', 'end_date', 'price'],
    fields: [roomType, ...dates, { name: 'price', label: 'Price per night', type: 'number' }],
  },
  {
    path: 'ota', endpoint: 'ota-configs', title: 'OTA connections', menu: '🔌', read: [], editable: true, removable: true,
    toolbar: { label: 'Pull now', path: 'pull' }, defaults: { enabled: true, simulated_feed: '[]' },
    columns: ['source', 'hotel_id', 'enabled', 'sync_status', 'last_synced_at'],
    fields: [{ name: 'source', label: 'OTA', options: ['booking_com', 'expedia', 'hotels_com'] }, { name: 'hotel_id', label: 'Hotel ID' },
      { name: 'api_key', label: 'API key (blank keeps current)', type: 'password', optional: true },
      { name: 'webhook_secret', label: 'Webhook secret (blank keeps current)', type: 'password', optional: true },
      { name: 'enabled', label: 'Enabled', type: 'checkbox', optional: true },
      { name: 'simulated_feed', label: 'Simulated OTA bookings (JSON)', type: 'json', optional: true }],
  },
  {
    path: 'sync-logs', endpoint: 'sync-logs', title: 'Sync log', menu: '🔄', read: [],
    columns: ['created_at', 'source', 'ota_booking_id', 'status', 'message'],
  },
  {
    path: 'alerts', endpoint: 'alerts', title: 'Alerts', menu: '🔔', read: ['fom', 'accountant'], write: ['fom'],
    columns: ['created_at', 'kind', 'message', 'is_read'],
    actions: [{ label: 'Mark read', path: 'read', roles: ['fom'], when: (r) => !r.is_read }],
  },
  {
    path: 'audit-logs', endpoint: 'audit-logs', title: 'Audit log', menu: '📜', read: ['fom', 'accountant'],
    columns: ['created_at', 'username', 'action', 'target', 'detail'],
  },
  {
    path: 'users', endpoint: 'users', title: 'Users', menu: '🔑', read: [], editable: true,
    columns: ['username', 'first_name', 'last_name', 'email', 'role', 'is_active'], defaults: { is_active: true },
    fields: [{ name: 'username', label: 'Username' }, { name: 'first_name', label: 'First name', optional: true },
      { name: 'last_name', label: 'Last name', optional: true }, { name: 'email', label: 'Email', type: 'email', optional: true },
      { name: 'role', label: 'Role', options: ['receptionist', 'fom', 'sale', 'accountant', 'admin'] },
      { name: 'password', label: 'Password (blank keeps current)', type: 'password', optional: true },
      { name: 'is_active', label: 'Active', type: 'checkbox', optional: true }],
  },
];
