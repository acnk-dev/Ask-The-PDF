import { splitAnswer } from "../../utils/answerFormat";

// One question and its answer. The answer can be waiting, failed, or done.
// selected: its sources are the ones in the panel; onSelect shows them there.
const AnswerCard = ({ message, selected, onSelect, onCite }) => {
    const ring = selected ? "ring-2 ring-accent" : "hover:ring-1 hover:ring-dash";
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
                <article
                    onClick={onSelect}
                    className={`max-w-2xl cursor-pointer rounded-[18px] bg-surface p-1.5 shadow-card ${ring}`}
                >
                    <div className="whitespace-pre-line px-4 pb-3 pt-3.5 text-[15px] leading-relaxed">
                        <AnswerText answer={message.answer} onCite={onCite} />
                    </div>
                    <div className="flex flex-wrap items-center gap-3 rounded-xl bg-chip px-3 py-2 font-mono text-[11px] tabular-nums text-faint">
                        <span>search {message.seconds.search} s</span>
                        <span>generate {message.seconds.generate} s</span>
                        <button
                            type="button"
                            onClick={onSelect}
                            className={`underline-offset-2 hover:underline ${selected ? "text-accent" : ""}`}
                        >
                            {selected ? `showing ${message.sources.length} excerpts →` : `${message.sources.length} excerpts`}
                        </button>
                    </div>
                </article>
            )}
        </div>
    );
};

// The answer with **bold** shown bold and [n] shown as clickable chips.
// Chips that follow each other ("[1][2][3]") sit in one no-wrap group, so they
// stay together instead of breaking across lines one by one.
const AnswerText = ({ answer, onCite }) => {
    const groups = groupCitations(splitAnswer(answer));
    return groups.map((group, index) => {
        if (group.type === "bold") {
            return <strong key={index}>{group.value}</strong>;
        }
        if (group.type === "text") {
            return <span key={index}>{group.value}</span>;
        }
        return (
            <span key={index} className="ml-1 inline-flex gap-1 whitespace-nowrap align-[2px]">
                {group.numbers.map((number) => (
                    <button
                        key={number}
                        type="button"
                        onClick={(event) => {
                            event.stopPropagation(); // don't also run the card's onClick
                            onCite(number);
                        }}
                        aria-label={`Show source ${number}`}
                        className="press rounded-md bg-accent-soft px-1.5 font-mono text-[11px] text-accent"
                    >
                        {number}
                    </button>
                ))}
            </span>
        );
    });
};

// Turns cite pieces that are next to each other into one { type: "cites", numbers: [...] }.
const groupCitations = (pieces) => {
    const groups = [];
    for (const piece of pieces) {
        const last = groups[groups.length - 1];
        if (piece.type === "cite" && last?.type === "cites") {
            last.numbers.push(piece.value);
        } else if (piece.type === "cite") {
            groups.push({ type: "cites", numbers: [piece.value] });
        } else {
            groups.push(piece);
        }
    }
    return groups;
};

export default AnswerCard;