export type MessageDeliveryStatus = "sending" | "sent" | "delivered" | "read" | "failed";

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
  updatedAt?: string;
  statusText?: string;
  phoneNumber?: string;
  currentUserRole?: "admin" | "member";
  members?: Array<{ id: number | string; name: string; avatarUrl?: string | null; role?: "admin" | "member" }>;
  messageRequestStatus?: "pending" | "accepted" | "blocked" | null;
  messageRequestDirection?: "incoming" | "outgoing" | null;
  messageRequestBlockedByMe?: boolean;
  messageRequestAcceptedAt?: string | null;
};
