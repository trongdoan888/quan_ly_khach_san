import api from './api';

// Downloads need the login token, so they go through axios instead of a plain link
export const download = async (url: string, params?: any) => {
  const response = await api.get(url, { params, responseType: 'blob' });
  const link = document.createElement('a');
  link.href = URL.createObjectURL(response.data);
  link.download = /filename="?([^";]+)/.exec(response.headers['content-disposition'] || '')?.[1] || 'download';
  link.click();
  URL.revokeObjectURL(link.href);
  return response.headers['x-warning'] as string | undefined;
};

// The browser's own print dialog also saves as PDF. textContent keeps record data inert.
export const printRecord = (title: string, rows: [string, string][]) => {
  const page = window.open('', '_blank');
  if (!page) return;
  const doc = page.document;
  doc.title = title;
  const add = (parent: HTMLElement, tag: string, text = '') => {
    const node = doc.createElement(tag);
    node.textContent = text;
    return parent.appendChild(node);
  };
  add(doc.head, 'style', 'body{font-family:serif;margin:48px}td,th{border:1px solid #999;padding:6px 14px;text-align:left}table{border-collapse:collapse}');
  add(doc.body, 'h2', 'Parkside Sunline Hotel');
  add(doc.body, 'p', '72 Đại Cồ Việt, Hai Bà Trưng, Hà Nội · 02439747272');
  add(doc.body, 'h3', title);
  const table = add(doc.body, 'table');
  rows.forEach(([label, value]) => {
    const line = add(table, 'tr');
    add(line, 'th', label);
    add(line, 'td', value);
  });
  page.print();
};
