'use client';

import { useCallback, useState } from 'react';
import MessageThread from '@/components/messages/MessageThread';
import { MessageThread as Thread } from '@/lib/api';
import ui from '@/components/ui/ui.module.css';

// The client's conversation with their law firm. New messages appear at once.
export default function ClientMessages() {
  const [firm, setFirm] = useState('');
  const onLoaded = useCallback((t: Thread) => {
    setFirm(t.firm_name ?? '');
    window.dispatchEvent(new Event('verdikt:messages-read'));   // the menu badge updates
  }, []);

  return (
    <div className={`${ui.page} ${ui.narrow}`}>
      <div style={{ marginBottom: 16 }}>
        {firm && <p className={ui.eyebrow}>{firm}</p>}
        <h1 className={ui.h1}>Messages</h1>
      </div>
      <MessageThread
        url="/api/v2/me/messages"
        me="client"
        emptyText="No messages yet. If you have a question about your case or your documents, write it below."
        onLoaded={onLoaded}
      />
      <p className={ui.hint} style={{ margin: '10px 0 0' }}>
        Please do not send documents here. Upload them on the My documents page.
      </p>
    </div>
  );
}
