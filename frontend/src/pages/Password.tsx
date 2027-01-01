import React, { useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import api from '../services/api';
import { t } from '../i18n';
import { useToast } from '../contexts/ToastContext';
import { errorText } from './Resource';

// UC03: ask for a link (/forgot-password), then choose a new password (/reset-password?uid&token)
const Password: React.FC<{ reset?: boolean }> = ({ reset }) => {
  const [value, setValue] = useState('');
  const [again, setAgain] = useState('');
  const [params] = useSearchParams();
  const { addToast } = useToast();
  const navigate = useNavigate();

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (reset && value !== again) return addToast('error', t('The passwords do not match'));
    try {
      const { data } = reset
        ? await api.post('/auth/password-reset/confirm/', { uid: params.get('uid'), token: params.get('token'), password: value })
        : await api.post('/auth/password-reset/', { email: value });
      addToast('success', t(data.detail));
      navigate('/login');
    } catch (error: any) {
      addToast('error', error.response?.data?.detail ? t(error.response.data.detail) : errorText(error));
    }
  };

  return (
    <div className="card" style={{ maxWidth: 420, margin: '15vh auto' }}>
      <div className="card-body">
        <h2 style={{ marginBottom: '1.25rem' }}>{t(reset ? 'Choose a new password' : 'Forgot password?')}</h2>
        <form onSubmit={submit}>
          <div className="form-group">
            <label className="form-label">{t(reset ? 'New password' : 'Registered email')}</label>
            <input className="form-input" type={reset ? 'password' : 'email'} required value={value} onChange={(e) => setValue(e.target.value)} />
          </div>
          {reset && (
            <div className="form-group">
              <label className="form-label">{t('Confirm password')}</label>
              <input className="form-input" type="password" required value={again} onChange={(e) => setAgain(e.target.value)} />
            </div>
          )}
          <button className="btn btn-primary">{t(reset ? 'Save' : 'Send link')}</button>
        </form>
        <p style={{ marginTop: '1rem' }}><Link to="/login">{t('Back to sign in')}</Link></p>
      </div>
    </div>
  );
};

export default Password;
