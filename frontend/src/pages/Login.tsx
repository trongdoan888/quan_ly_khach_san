import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useAuth } from '../contexts/AuthContext';
import { useToast } from '../contexts/ToastContext';

const Login: React.FC = () => {
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [loading, setLoading] = useState(false);
  const { login } = useAuth();
  const { addToast } = useToast();
  const navigate = useNavigate();

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    try {
      await login({ username, password });
      addToast('success', 'Login successful!');
      navigate('/');
    } catch (error: any) {
      addToast('error', error.response?.data?.detail || 'Login failed. Please try again.');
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
          <p>Reservations, rooms, partners and revenue in one calm, considered workspace.</p>
        </div>
        <div className="eyebrow">Indirect booking management</div>
      </div>
      <div className="login-form">
        <form onSubmit={handleSubmit}>
          <h2>Welcome back</h2>
          <p style={{ color: 'var(--text-light)', marginBottom: '2rem' }}>Sign in to continue.</p>
          <div className="form-group">
            <label className="form-label" htmlFor="username">Username</label>
            <input id="username" className="form-input" value={username} autoComplete="username" autoFocus required
              onChange={(e) => setUsername(e.target.value)} />
          </div>
          <div className="form-group">
            <label className="form-label" htmlFor="password">Password</label>
            <input id="password" type="password" className="form-input" value={password} autoComplete="current-password" required
              onChange={(e) => setPassword(e.target.value)} />
          </div>
          <button type="submit" className="btn btn-primary" disabled={loading}>
            {loading ? 'Signing in…' : 'Sign in'}
          </button>
          <p style={{ color: 'var(--text-light)', marginTop: '1.25rem', fontSize: '0.8125rem' }}>
            Accounts are created by your administrator.
          </p>
        </form>
      </div>
    </div>
  );
};

export default Login;
