import React, { useState } from 'react';
import { t, lang, switchLanguage } from '../i18n';
import { Link, useNavigate } from 'react-router-dom';
import { useAuth } from '../contexts/AuthContext';
import { useToast } from '../contexts/ToastContext';

const Login: React.FC = () => {
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [loading, setLoading] = useState(false);
  const { login } = useAuth();
  const { addToast } = useToast();
  const navigate = useNavigate();

  React.useEffect(() => {
    if (sessionStorage.getItem('expired')) {
      sessionStorage.removeItem('expired');
      addToast('error', t('Your session has expired.'));
    }
  }, []);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    try {
      await login({ username, password });
      addToast('success', t('Login successful!'));
      navigate('/');
    } catch (error: any) {
      const detail = error.response?.data?.detail;
      addToast('error', detail ? t(detail) : t('Login failed. Please try again.'));
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="login">
      <div className="login-art">
        <div className="eyebrow">72 Đại Cồ Việt · Hà Nội</div>
        <div>
          <h1>Parkside Sunline Hotel</h1>
          <p>{t('Reservations, rooms, partners and revenue in one calm, considered workspace.')}</p>
        </div>
        <div className="eyebrow">{t('Indirect booking management')}</div>
      </div>
      <div className="login-form">
        <button type="button" className="icon-btn lang" onClick={switchLanguage} title="Tiếng Việt / English">
          {lang === 'vi' ? 'EN' : 'VI'}
        </button>
        <form onSubmit={handleSubmit}>
          <h2>{t('Welcome back')}</h2>
          <p style={{ color: 'var(--text-light)', marginBottom: '2rem' }}>{t('Sign in to continue.')}</p>
          <div className="form-group">
            <label className="form-label" htmlFor="username">{t('Username')}</label>
            <input id="username" className="form-input" value={username} autoComplete="username" autoFocus required
              onChange={(e) => setUsername(e.target.value)} />
          </div>
          <div className="form-group">
            <label className="form-label" htmlFor="password">{t('Password')}</label>
            <input id="password" type="password" className="form-input" value={password} autoComplete="current-password" required
              onChange={(e) => setPassword(e.target.value)} />
          </div>
          <button type="submit" className="btn btn-primary" disabled={loading}>
            {loading ? t('Signing in…') : t('Sign in')}
          </button>
          <p style={{ marginTop: '0.75rem' }}><Link to="/forgot-password">{t('Forgot password?')}</Link></p>
          <p style={{ color: 'var(--text-light)', marginTop: '1.25rem', fontSize: '0.8125rem' }}>
            {t('Accounts are created by your administrator.')}
          </p>
        </form>
      </div>
    </div>
  );
};

export default Login;
