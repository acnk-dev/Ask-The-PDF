import { splitAnswer } from "../../utils/answerFormat";

// One question and its answer. The answer can be waiting, failed, or done.
const AnswerCard = ({ message, onCite }) => {
    return (
        <div className="flex flex-col gap-3">
            <div className="max-w-[80%] self-end rounded-[18px] bg-btn px-4 py-2.5 text-btn-ink">
                {message.question}
            </div>

            {message.pending && (
                <div className="w-fit rounded-[18px] bg-surface px-4 py-3 text-sm text-faint shadow-card">
                    <span className="animate-pulse">Searching the PDF and writing an answer…</span>
                </div>
            )}

            {message.error && (
                <div className="w-fit rounded-[18px] bg-surface px-4 py-3 text-sm text-danger shadow-card">
                    {message.error}
                </div>
            )}

            {message.answer && (
                <article className="max-w-2xl rounded-[18px] bg-surface p-1.5 shadow-card">
                    <div className="whitespace-pre-line px-4 pb-3 pt-3.5 text-[15px] leading-relaxed">
                        <AnswerText answer={message.answer} onCite={onCite} />
                    </div>
                    <div className="flex flex-wrap gap-3 rounded-xl bg-chip px-3 py-2 font-mono text-[11px] tabular-nums text-faint">
                        <span>search {message.seconds.search} s</span>
                        <span>generate {message.seconds.generate} s</span>
                        <span>{message.sources.length} excerpts</span>
                    </div>
                </article>
            )}
        </div>
    );
};

// The answer with **bold** shown bold and [n] shown as clickable chips.
const AnswerText = ({ answer, onCite }) => {
    const pieces = splitAnswer(answer);
    return pieces.map((piece, index) => {
        if (piece.type === "bold") {
            return <strong key={index}>{piece.value}</strong>;
        }
        if (piece.type === "cite") {
            return (
                <button
                    key={index}
                    type="button"
                    onClick={() => onCite(piece.value)}
                    aria-label={`Show source ${piece.value}`}
                    className="press mx-0.5 rounded-md bg-accent-soft px-1.5 align-[2px] font-mono text-[11px] text-accent"
                >
                    {piece.value}
                </button>
            );
        }
        return <span key={index}>{piece.value}</span>;
    });
};

export default AnswerCard;