import { useEffect, useState } from "react";
import { loadMessages, saveMessages } from "../utils/chatStorage";

// A document's messages, loaded from localStorage when the chat opens and
// saved again every time they change.
export const useChatHistory = (documentId) => {
    // The function form runs only once, on the first render: no reading storage on every render.
    const [messages, setMessages] = useState(() => loadMessages(documentId));

    useEffect(() => {
        saveMessages(documentId, messages);
    }, [documentId, messages]);

    const clearMessages = () => {
        setMessages([]);
    };

    return { messages, setMessages, clearMessages };
};