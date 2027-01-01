import React from 'react';
import { lang } from '../i18n';
import { useAuth } from '../contexts/AuthContext';

const vietnamese: Record<string, [string, string[]]> = {
  receptionist: ['Lễ tân', [
    'Room map: xem phòng trống, đã đặt, đang ở theo ngày.',
    'Reservations → New Reservation: chọn khách, phòng, ngày, nguồn đặt.',
    'Nút Check in / Check out trên từng booking. Hủy sau check-in phải nhờ FOM.',
  ]],
  fom: ['Quản lý Front Office', [
    'Booking conflicts: chọn "Accept OTA data" hoặc "Keep ours".',
    'Payments: duyệt hoặc từ chối yêu cầu hoàn tiền.',
    'Reports, Alerts, Audit log: theo dõi KPI và thao tác.',
  ]],
  sale: ['Kinh doanh', [
    'Partner contracts: tạo hợp đồng rồi bấm Activate.',
    'Allotments: số phòng cam kết và ngày cut-off.',
    'Quotes: báo giá theo kênh.',
  ]],
  accountant: ['Kế toán', [
    'Payments: ghi nhận thanh toán, gửi yêu cầu hoàn tiền.',
    'Invoices: tạo, phát hành (Issue), đánh dấu đã thanh toán.',
    'Reports và Commission policies để đối soát.',
  ]],
  admin: ['Quản trị', [
    'Users: tạo tài khoản, đổi vai trò, khóa tài khoản.',
    'OTA connections: cấu hình và bấm Pull now. Sync log để xem kết quả.',
    'Dynamic prices, Commission policies: giá và hoa hồng.',
    'Permissions: chỉnh quyền từng vai trò. Business rules: phí, phụ thu, ngưỡng cảnh báo.',
  ]],
  housekeeping: ['Buồng phòng', ['Sơ đồ phòng: bấm vào phòng để đổi trạng thái bẩn / đang dọn / sẵn sàng.']],
  hr: ['Nhân sự', ['Báo cáo: hiệu suất và hoa hồng nhân viên, xuất CSV trả lương.', 'Nhật ký thao tác: theo dõi thao tác của nhân viên.']],
  owner: ['Chủ khách sạn', ['Báo cáo và Chốt ngày: theo dõi doanh thu.', 'Yêu cầu phê duyệt: duyệt thay khi FOM vắng.']],
};

const english: Record<string, [string, string[]]> = {
  receptionist: ['Front desk', [
    'Room map: see which rooms are free, booked or occupied on a date.',
    'Reservations → New Reservation: choose guest, room, dates and source.',
    'Use Check in / Check out on each booking. Cancelling after check-in needs the FOM.',
  ]],
  fom: ['Front Office Manager', [
    'Booking conflicts: choose "Accept OTA data" or "Keep ours".',
    'Payments: approve or reject refund requests.',
    'Reports, Alerts, Audit log: follow KPIs and activity.',
  ]],
  sale: ['Sales', [
    'Partner contracts: create a contract, then Activate it.',
    'Allotments: committed rooms and cut-off date.',
    'Quotes: price a stay per channel.',
  ]],
  accountant: ['Accounting', [
    'Payments: record payments and request refunds.',
    'Invoices: create, Issue, then Mark paid.',
    'Reports and Commission policies for reconciliation.',
  ]],
  admin: ['Administration', [
    'Users: create accounts, change roles, disable accounts.',
    'OTA connections: configure and Pull now. Check the Sync log.',
    'Dynamic prices and Commission policies: rates and fees.',
    'Permissions: rights of each role. Business rules: fees, surcharges, alert thresholds.',
  ]],
  housekeeping: ['Housekeeping', ['Room map: click a room to mark it dirty, cleaning or ready.']],
  hr: ['Human resources', ['Reports: staff performance and payroll commission CSV.', 'Audit log: follow staff activity.']],
  owner: ['Hotel owner', ['Reports and Daily close: follow revenue.', 'Approval requests: decide when the FOM is away.']],
};

const guides = lang === 'vi' ? vietnamese : english;

const Help: React.FC = () => {
  const { user } = useAuth();
  const shown = user?.role === 'admin' ? Object.values(guides) : [guides[user?.role || 'receptionist']];
  return (
    <div>
      <h1 style={{ marginBottom: '1.5rem' }}>{lang === 'vi' ? 'Hướng dẫn sử dụng' : 'User guide'}</h1>
      {shown.map(([title, steps]) => (
        <div className="card" key={title} style={{ marginBottom: '1rem' }}>
          <div className="card-body">
            <h3>{title}</h3>
            <ul>{steps.map((s) => <li key={s}>{s}</li>)}</ul>
          </div>
        </div>
      ))}
    </div>
  );
};

export default Help;
