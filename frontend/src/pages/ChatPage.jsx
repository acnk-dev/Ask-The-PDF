import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useOutletContext, useParams } from "react-router-dom";
import AnswerCard from "../components/chat/AnswerCard";
import QuestionInput from "../components/chat/QuestionInput";
import SourcesPanel from "../components/chat/SourcesPanel";
import ConfirmDialog from "../components/common/ConfirmDialog";
import { Trash2 } from "lucide-react";
import { useChatHistory } from "../hooks/useChatHistory";
import { useRequest } from "../hooks/useRequest";
import { deleteMessages } from "../utils/chatStorage";
import { documentMeta, formatDate } from "../utils/format";

// key={documentId}: React treats each document's chat as a new component,
// so switching documents starts with an empty conversation.
const ChatPage = () => {
    const { documentId } = useParams();
    return <Conversation key={documentId} documentId={documentId} />;
};

const Conversation = ({ documentId }) => {
    const { documents, documentsLoading, refreshDocuments } = useOutletContext();
    const navigate = useNavigate();
    const askRequest = useRequest();
    const deleteRequest = useRequest();

    // Each message: { question, pending, answer, sources, seconds, error }
    const { messages, setMessages, clearMessages } = useChatHistory(documentId);
    // Whose sources the panel shows: the last saved answer, if there is one.
    const [activeMessage, setActiveMessage] = useState(messages.length > 0 ? messages.length - 1 : null);
    const [activeSource, setActiveSource] = useState(null); // the citation that was clicked
    const [confirming, setConfirming] = useState(null); // which dialog is open: "delete", "clear" or null
    const bottomRef = useRef(null);

    const document = documents.find((item) => item.id === documentId);

    // Keep the newest message in view.
    useEffect(() => {
        bottomRef.current?.scrollIntoView({ behavior: "smooth" });
    }, [messages]);

    // Bring a clicked citation's source card into view.
    useEffect(() => {
        if (activeSource !== null) {
            window.document.getElementById(`source-${activeSource}`)?.scrollIntoView({ behavior: "smooth", block: "nearest" });
        }
    }, [activeSource, activeMessage]);

    const askQuestion = async (question) => {
        const index = messages.length;
        setMessages([...messages, { question: question, pending: true }]);
        setActiveMessage(index);
        setActiveSource(null);

        const { body, error } = await askRequest.sendRequest({
            url: `/documents/${documentId}/ask`,
            method: "post",
            data: { question: question },
        });

        const finished = body
            ? { question: question, ...body.data }
            : { question: question, error: error };
        // Replace the waiting message with the finished one.
        setMessages((current) => current.map((message, i) => (i === index ? finished : message)));
    };

    const showSource = (messageIndex, sourceNumber) => {
        setActiveMessage(messageIndex);
        setActiveSource(sourceNumber);
    };

    // Clicking a card in the panel: open it, or close it if it's already open.
    const toggleSource = (sourceNumber) => {
        setActiveSource(activeSource === sourceNumber ? null : sourceNumber);
    };

    const selectMessage = (messageIndex) => {
        setActiveMessage(messageIndex);
        setActiveSource(null);
    };

    const clearChat = () => {
        clearMessages();
        setActiveMessage(null);
        setActiveSource(null);
        setConfirming(null);
    };

    const deleteDocument = async () => {
        const { body } = await deleteRequest.sendRequest({ url: `/documents/${documentId}`, method: "delete" });
        if (body) {
            deleteMessages(documentId);
            await refreshDocuments();
            navigate("/");
        }
    };

    if (!document) {
        if (documentsLoading) {
            return null;
        }
        return (
            <div className="flex flex-1 flex-col items-center justify-center gap-3 p-6 text-center">
                <h1 className="text-lg font-semibold">Document not found</h1>
                <p className="text-sm text-muted">It may have been deleted.</p>
                <Link to="/upload" className="press rounded-full bg-btn px-5 py-2.5 text-sm font-medium text-btn-ink">
                    Upload a PDF
                </Link>
            </div>
        );
    }

    const shownMessage = messages[activeMessage];

    return (
        <>
            <header className="flex flex-wrap items-center justify-between gap-3 bg-page px-6 py-4 shadow-[0_1px_0_var(--line)]">
                <div className="flex min-w-0 flex-col gap-0.5">
                    <h1 className="truncate text-base font-semibold tracking-tight">{document.filename}</h1>
                    <span className="font-mono text-xs tabular-nums text-faint">
                        {documentMeta(document)} · added {formatDate(document.created_at)}
                    </span>
                </div>
                <div className="flex items-center gap-2">
                    {messages.length > 0 && (
                        <button
                            type="button"
                            onClick={() => setConfirming("clear")}
                            disabled={askRequest.loading}
                            className="press h-9 rounded-full px-3 text-xs text-muted hover:bg-chip disabled:opacity-50"
                        >
                            Clear chat
                        </button>
                    )}
                    <button
                        type="button"
                        onClick={() => setConfirming("delete")}
                        aria-label="Delete document"
                        className="press flex h-9 w-9 items-center justify-center rounded-full text-muted hover:bg-chip hover:text-danger"
                    >
                        <Trash2 size={16} />
                    </button>
                </div>
            </header>

            <div className="flex min-h-0 flex-1 flex-col lg:flex-row">
                <section className="flex min-h-0 min-w-0 flex-1 flex-col gap-5 px-8 pb-6 pt-7">
                    <div className="-m-1 flex min-h-0 flex-1 flex-col gap-6 overflow-y-auto p-1">
                        {messages.length === 0 && (
                            <div className="m-auto max-w-sm text-center text-sm text-muted">
                                Ask anything about <span className="font-medium text-ink">{document.filename}</span>.
                                Click a citation like <span className="rounded-md bg-accent-soft px-1.5 font-mono text-[11px] text-accent">1</span> to
                                see the excerpt it came from.
                            </div>
                        )}
                        {messages.map((message, index) => (
                            <AnswerCard
                                key={index}
                                message={message}
                                selected={index === activeMessage}
                                onSelect={() => selectMessage(index)}
                                onCite={(number) => showSource(index, number)}
                            />
                        ))}
                        <div ref={bottomRef} />
                    </div>
                    <QuestionInput onAsk={askQuestion} disabled={askRequest.loading} />
                </section>

                <SourcesPanel message={shownMessage} activeSource={activeSource} onSourceClick={toggleSource} />
            </div>

            <ConfirmDialog
                open={confirming === "delete"}
                title="Delete this document?"
                message={`${document.filename} and its ${document.chunk_count} chunks will be removed, along with this chat. This can't be undone.`}
                confirmLabel="Delete"
                danger
                loading={deleteRequest.loading}
                error={deleteRequest.error}
                onConfirm={deleteDocument}
                onCancel={() => setConfirming(null)}
            />
            <ConfirmDialog
                open={confirming === "clear"}
                title="Clear this chat?"
                message="All questions and answers for this document are removed from this browser. The document itself stays."
                confirmLabel="Clear chat"
                onConfirm={clearChat}
                onCancel={() => setConfirming(null)}
            />
        </>
    );
};

export default ChatPage;