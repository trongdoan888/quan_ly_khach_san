export interface Field {
  name: string;
  label: string;
  type?: 'text' | 'number' | 'date' | 'password' | 'email' | 'checkbox' | 'json' | 'textarea';
  options?: string[];
  from?: { endpoint: string; label: string; value?: string };
  optional?: boolean;
}

export interface Action {
  label: string;
  path?: string;
  url?: string; // instead of /endpoint/id/path/
  roles?: string[]; // fixed roles; otherwise the write right of the module is needed
  when?: (row: any) => boolean;
  ask?: string[]; // values to prompt for before posting
  body?: (row: any, answers: Record<string, string>) => any;
  kind?: 'upload' | 'download' | 'print';
}

export interface ResourceConfig {
  path: string;
  endpoint: string;
  module: string; // permission module; one that does not exist means admin only
  title: string;
  columns: string[];
  fields?: Field[];
  defaults?: Record<string, any>;
  editable?: boolean;
  removable?: boolean;
  removeLabel?: string;
  rowWhen?: (row: any) => boolean; // which rows may be edited or removed
  toolbar?: { label: string; path: string };
  actions?: Action[];
}

export const SOURCES = ['booking_com', 'expedia', 'hotels_com', 'agoda', 'beds24', 'walk_in', 'phone', 'email', 'website', 'agent', 'other'];

const dates: Field[] = [
  { name: 'start_date', label: 'Start date', type: 'date' },
  { name: 'end_date', label: 'End date', type: 'date' },
];
const roomType: Field = { name: 'room_type', label: 'Room type', from: { endpoint: 'rooms/types', label: 'name' } };

const number = (name: string, label: string): Field => ({ name, label, type: 'number' });
const text = (name: string, label: string, optional = false): Field => ({ name, label, optional });
const long = (name: string, label: string): Field => ({ name, label, type: 'textarea', optional: true });
const draft = (r: any) => r.status === 'draft';
const pending = (r: any) => r.status === 'pending';
const APPROVERS = ['fom', 'owner'];
const buyer: Field[] = [{ name: 'is_vat_invoice', label: 'VAT (red) invoice', type: 'checkbox', optional: true },
  text('buyer_name', 'Buyer name', true), text('company_name', 'Company name', true), text('tax_code', 'Tax code', true),
  text('address', 'Address', true), { name: 'email', label: 'Invoice email', type: 'email', optional: true }];

export const resources: ResourceConfig[] = [
  {
    path: 'room-types', endpoint: 'rooms/types', module: 'resources', title: 'Room types', editable: true, removable: true,
    columns: ['name', 'base_price', 'amenities', 'description'],
    fields: [text('name', 'Name'), number('base_price', 'Base price'), long('amenities', 'Amenities'), long('description', 'Description')],
  },
  {
    path: 'blockages', endpoint: 'blockages', module: 'blockages', title: 'Room blockages', editable: true, removable: true,
    columns: ['room', 'start_date', 'end_date', 'reason'],
    fields: [{ name: 'room', label: 'Room', from: { endpoint: 'room-map', label: 'room_number' } }, ...dates, text('reason', 'Reason')],
  },
  {
    path: 'conflicts', endpoint: 'conflicts', module: 'conflicts', title: 'Booking conflicts',
    columns: ['source', 'ota_booking_id', 'reason', 'ota_data', 'status', 'created_at'],
    actions: [
      { label: 'Accept OTA data', path: 'accept_ota', when: (r) => r.status === 'manual_review' },
      { label: 'Keep ours', path: 'override', when: (r) => r.status === 'manual_review' },
    ],
  },
  {
    path: 'quotations', endpoint: 'quotations', module: 'quotes', title: 'Quotations', editable: true, removable: true,
    rowWhen: (r) => r.status === 'new',
    columns: ['code', 'partner', 'room_type_name', 'rooms', 'check_in_date', 'check_out_date', 'nightly_price', 'total', 'valid_until', 'status', 'expired'],
    fields: [text('partner', 'Partner'), { name: 'contact_email', label: 'Email', type: 'email', optional: true }, roomType,
      number('rooms', 'Number of rooms'), { name: 'check_in_date', label: 'Check-in Date', type: 'date' },
      { name: 'check_out_date', label: 'Check-out Date', type: 'date' }, number('nightly_price', 'Price per night'),
      long('terms', 'Terms'), { name: 'valid_until', label: 'Valid until', type: 'date' }],
    actions: [
      { label: 'Send', path: 'send', when: (r) => r.status === 'new' && !r.expired },
      { label: 'Accept', path: 'accept', when: (r) => r.status === 'sent' && !r.expired },
      { label: 'Reject', path: 'reject', when: (r) => ['new', 'sent'].includes(r.status) },
      { label: 'Create contract', path: 'create_contract', when: (r) => r.status === 'accepted' },
      { label: 'Print / PDF', kind: 'print', roles: ['fom', 'sale', 'accountant', 'owner'] },
    ],
  },
  {
    path: 'contracts', endpoint: 'contracts', module: 'contracts', title: 'Partner contracts', editable: true,
    columns: ['id', 'partner', 'start_date', 'end_date', 'commission_percent', 'document', 'status'],
    fields: [text('partner', 'Partner'), ...dates, number('commission_percent', 'Commission %'),
      long('payment_terms', 'Payment terms'), long('legal_info', 'Legal information'), long('cancellation_terms', 'Cancellation terms')],
    defaults: { commission_percent: 0 },
    actions: [
      { label: 'Upload document', path: 'attach', kind: 'upload', when: (r) => ['draft', 'active'].includes(r.status) },
      { label: 'Download', path: 'document', kind: 'download', roles: ['receptionist', 'fom', 'sale', 'accountant', 'owner'], when: (r) => !!r.document },
      { label: 'Activate', path: 'activate', when: draft },
      { label: 'Terminate', path: 'terminate', when: (r) => ['draft', 'active'].includes(r.status) },
    ],
  },
  {
    path: 'allotments', endpoint: 'allotments', module: 'contracts', title: 'Allotments', editable: true, removable: true,
    columns: ['contract', 'room_type', 'start_date', 'end_date', 'committed', 'used', 'remaining', 'cutoff_date', 'released'],
    fields: [{ name: 'contract', label: 'Contract', from: { endpoint: 'contracts', label: 'partner' } }, roomType, ...dates,
      number('committed', 'Committed rooms'), { name: 'cutoff_date', label: 'Cut-off date', type: 'date' }],
    actions: [{ label: 'Request withdrawal', url: '/approvals/', ask: ['quantity', 'reason'], when: (r) => r.remaining > 0,
      body: (r, a) => ({ kind: 'withdraw', target: String(r.id), ...a }) }],
  },
  {
    path: 'approvals', endpoint: 'approvals', module: 'approvals', title: 'Approval requests',
    columns: ['id', 'kind', 'target', 'amount', 'quantity', 'reason', 'requester', 'status', 'decider', 'decision_note', 'created_at'],
    actions: [
      { label: 'Approve', path: 'approve', roles: APPROVERS, ask: ['note'], when: pending },
      { label: 'Reject', path: 'reject', roles: APPROVERS, ask: ['note'], when: pending },
    ],
  },
  {
    path: 'services', endpoint: 'services', module: 'services', title: 'Extra services', editable: true, removable: true,
    columns: ['reservation', 'description', 'amount', 'created_at'],
    fields: [text('reservation', 'Reservation number'), text('description', 'Description'), number('amount', 'Amount')],
  },
  {
    path: 'payments', endpoint: 'payments', module: 'payments', title: 'Payments & refunds',
    columns: ['id', 'reservation', 'amount', 'method', 'status', 'refund_status', 'refund_amount', 'refund_reason', 'created_at'],
    fields: [text('reservation', 'Reservation number'), number('amount', 'Amount'),
      { name: 'method', label: 'Method', options: ['cash', 'bank_transfer', 'credit_card', 'ota_collect'] },
      { name: 'allow_overpay', label: 'Allow overpayment', type: 'checkbox', optional: true }],
    actions: [
      { label: 'Request refund', path: 'request_refund', roles: ['receptionist', 'accountant'], ask: ['amount', 'reason'],
        when: (r) => r.status === 'completed' && ['', 'rejected'].includes(r.refund_status) },
      { label: 'Approve', path: 'approve_refund', roles: APPROVERS, when: (r) => r.refund_status === 'requested' },
      { label: 'Reject', path: 'reject_refund', roles: APPROVERS, when: (r) => r.refund_status === 'requested' },
      { label: 'Pay refund', path: 'refund', roles: ['accountant'], when: (r) => r.refund_status === 'approved' },
    ],
  },
  {
    path: 'invoices', endpoint: 'invoices', module: 'invoices', title: 'Invoices', editable: true, removable: true, rowWhen: draft,
    columns: ['number', 'reservation', 'buyer_name', 'company_name', 'tax_code', 'amount', 'vat_amount', 'is_vat_invoice', 'status', 'created_at'],
    fields: [text('reservation', 'Reservation number'), ...buyer],
    actions: [
      { label: 'Issue', path: 'issue', when: draft },
      { label: 'Mark paid', path: 'pay', when: (r) => r.status === 'issued' },
      { label: 'Cancel', path: 'cancel', when: (r) => ['draft', 'issued'].includes(r.status) },
      { label: 'Print / PDF', kind: 'print', roles: ['fom', 'sale', 'accountant', 'owner'] },
      { label: 'XML', path: 'xml', kind: 'download', roles: ['fom', 'accountant', 'owner'] },
    ],
  },
  {
    path: 'daily-close', endpoint: 'daily-closes', module: 'daily_close', title: 'Daily close',
    columns: ['date', 'room_revenue', 'service_revenue', 'payments', 'room_nights', 'occupancy', 'adr', 'revpar', 'created_at'],
    fields: [{ name: 'date', label: 'Date', type: 'date' }, { name: 'force', label: 'Close even with pending payments', type: 'checkbox', optional: true }],
  },
  {
    path: 'commissions', endpoint: 'policies', module: 'commissions', title: 'Commission policies', editable: true, removable: true,
    columns: ['source', 'staff', 'percent', 'bonus', 'min_amount', 'start_date', 'end_date'],
    fields: [{ name: 'source', label: 'Source', options: SOURCES, optional: true },
      { name: 'staff', label: 'Staff member', from: { endpoint: 'staff', label: 'username' }, optional: true },
      number('percent', 'Percent'), number('bonus', 'Bonus per booking'), number('min_amount', 'Applies from amount'), ...dates],
    defaults: { bonus: 0, min_amount: 0 },
  },
  {
    path: 'pricing', endpoint: 'prices', module: 'pricing', title: 'Dynamic prices', editable: true, removable: true,
    columns: ['room_type', 'start_date', 'end_date', 'price'],
    fields: [roomType, ...dates, number('price', 'Price per night')],
  },
  {
    path: 'rules', endpoint: 'rules', module: 'rules', title: 'Business rules', editable: true, removable: true, removeLabel: 'Reset to default',
    columns: ['label', 'value', 'default'],
    fields: [number('value', 'Value')],
  },
  {
    path: 'ota', endpoint: 'ota-configs', module: 'ota', title: 'OTA connections', editable: true, removable: true,
    toolbar: { label: 'Pull now', path: 'pull' }, defaults: { enabled: true, simulated_feed: '[]' },
    columns: ['source', 'hotel_id', 'enabled', 'sync_status', 'last_synced_at'],
    fields: [{ name: 'source', label: 'OTA', options: ['booking_com', 'expedia', 'hotels_com', 'agoda', 'beds24'] }, { name: 'hotel_id', label: 'Hotel ID' },
      { name: 'api_key', label: 'API key (blank keeps current)', type: 'password', optional: true },
      { name: 'webhook_secret', label: 'Webhook secret (blank keeps current)', type: 'password', optional: true },
      { name: 'enabled', label: 'Enabled', type: 'checkbox', optional: true },
      { name: 'simulated_feed', label: 'Simulated OTA bookings (JSON)', type: 'json', optional: true }],
  },
  {
    path: 'sync-logs', endpoint: 'sync-logs', module: 'ota', title: 'Sync log',
    columns: ['created_at', 'source', 'ota_booking_id', 'status', 'message'],
  },
  {
    path: 'alerts', endpoint: 'alerts', module: 'alerts', title: 'Alerts',
    columns: ['created_at', 'kind', 'message', 'is_read'],
    actions: [{ label: 'Mark read', path: 'read', when: (r) => !r.is_read }],
  },
  {
    path: 'audit-logs', endpoint: 'audit-logs', module: 'audit', title: 'Audit log',
    columns: ['created_at', 'username', 'action', 'target', 'detail'],
  },
  {
    path: 'users', endpoint: 'users', module: 'users', title: 'Users', editable: true,
    columns: ['username', 'first_name', 'last_name', 'email', 'role', 'is_active'], defaults: { is_active: true },
    fields: [{ name: 'username', label: 'Username' }, { name: 'first_name', label: 'First name', optional: true },
      { name: 'last_name', label: 'Last name', optional: true }, { name: 'email', label: 'Email', type: 'email', optional: true },
      { name: 'role', label: 'Role', options: ['receptionist', 'fom', 'sale', 'accountant', 'housekeeping', 'hr', 'owner', 'admin'] },
      { name: 'password', label: 'Password (blank keeps current)', type: 'password', optional: true },
      { name: 'is_active', label: 'Active', type: 'checkbox', optional: true }],
  },
];
