import Image from "next/image";

export type ConversationRowData = {
  id: string;
  name: string;
  avatarUrl: string | null;
  latestMessage: string | null;
  timestamp: string;
  unreadCount: number;
  selected: boolean;
  previewPrefix?: string;
};

export default function ConversationRow({ conversation }: { conversation: ConversationRowData }) {
  return (
    <button type="button" className={`conversation-row${conversation.selected ? " is-selected" : ""}`} aria-current={conversation.selected ? "true" : undefined}>
      <span className="conversation-avatar">
        {conversation.avatarUrl ? <Image src={conversation.avatarUrl} alt="" width={48} height={48} /> : <span>{conversation.name.slice(0, 1).toUpperCase()}</span>}
      </span>
      <span className="conversation-row-copy">
        <span className="conversation-row-title"><strong>{conversation.name}</strong><time>{conversation.timestamp}</time></span>
        <span className="conversation-row-preview"><span>{conversation.latestMessage ?? ""}</span>{conversation.unreadCount > 0 && <b>{conversation.unreadCount}</b>}</span>
      </span>
    </button>
  );
}
