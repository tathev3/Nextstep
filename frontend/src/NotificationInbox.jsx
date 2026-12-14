import React, {useEffect, useState} from 'react';
import {Bell} from 'lucide-react';
import {api} from './api';

export default function NotificationInbox() {
  const [notifications, setNotifications] = useState([]);
  const [error, setError] = useState('');

  useEffect(() => {
    let active = true;
    async function refresh() {
      try {
        const items = await api('/notifications');
        if (active) {
          setNotifications(items);
          setError('');
        }
      } catch (error) {
        if (active) setError(error.message);
      }
    }
    refresh();
    const timer = setInterval(refresh, 10000);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, []);

  return <section className="notification-inbox" aria-label="Notifications">
    <h2><Bell size={20}/> Notifications</h2>
    {error ? <p role="status">Notifications are temporarily unavailable.</p> :
      notifications.length ? <ul>{notifications.slice(0, 5).map(item =>
        <li key={item.event_id}><span>{item.message}</span>
          <time dateTime={item.created_at}>{new Date(item.created_at).toLocaleString()}</time>
        </li>)}</ul> : <p>New application notifications will appear here.</p>}
  </section>;
}
