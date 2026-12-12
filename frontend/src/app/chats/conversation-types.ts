export type MessageDeliveryStatus = "sending" | "sent" | "delivered" | "read";

export type ConversationMessage = {
  id: string;
  senderId: number | string;
  senderName?: string;
  senderAvatarUrl?: string | null;
  text: string;
  createdAt: string;
  status?: MessageDeliveryStatus;
  clientMessageId?: string;
};

export type ChatConversation = {
  id: string;
  name: string;
  avatarUrl: string | null;
  isGroup: boolean;
  statusText?: string;
  phoneNumber?: string;
  members?: Array<{ id: number | string; name: string; avatarUrl?: string | null }>;
  messageRequestStatus?: "pending" | "accepted" | "blocked" | null;
  messageRequestDirection?: "incoming" | "outgoing" | null;
  messageRequestBlockedByMe?: boolean;
};
