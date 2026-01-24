import { CHAT_KEY_PREFIX } from "../constants/constants";

// Reading and writing a document's chat in localStorage.
// Every call is wrapped in try/catch: storage can be full, blocked (private
// mode) or hold broken JSON, and the chat should still work for this visit.

export const loadMessages = (documentId) => {
    try {
        const saved = localStorage.getItem(CHAT_KEY_PREFIX + documentId);
        return saved ? JSON.parse(saved) : [];
    } catch {
        return [];
    }
};

export const saveMessages = (documentId, messages) => {
    // A message still waiting for its answer would show "Searching…" forever
    // after a refresh, so only finished ones are saved.
    const finished = messages.filter((message) => !message.pending);
    try {
        if (finished.length === 0) {
            localStorage.removeItem(CHAT_KEY_PREFIX + documentId);
        } else {
            localStorage.setItem(CHAT_KEY_PREFIX + documentId, JSON.stringify(finished));
        }
    } catch {

    }
};

export const deleteMessages = (documentId) => {
    try {
        localStorage.removeItem(CHAT_KEY_PREFIX + documentId);
    } catch {

    }
};