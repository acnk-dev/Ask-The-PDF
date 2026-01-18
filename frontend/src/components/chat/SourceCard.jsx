// One excerpt the answer was built from. V and K are its rank in the vector
// and keyword searches ("–" when that search didn't find it).
const SourceCard = ({ source, active }) => {
    const ring = active ? "ring-2 ring-accent" : "";
    return (
        <div id={`source-${source.number}`} className={`flex flex-col gap-1.5 rounded-xl bg-surface px-3.5 py-3 shadow-card ${ring}`}>
            <div className="flex items-center gap-2 font-mono text-[11px] tabular-nums">
                <span className="flex h-[18px] min-w-[18px] items-center justify-center rounded-md bg-accent-soft text-accent">
                    {source.number}
                </span>
                <span className="text-muted">p. {source.page}</span>
                <span className="flex-1" />
                <span className="text-faint">
                    V{source.vector_rank ?? "–"} · K{source.keyword_rank ?? "–"}
                </span>
            </div>
            {source.section && <div className="text-xs font-medium text-muted">{shortSection(source.section)}</div>}
            <div className={`text-xs leading-normal text-faint ${active ? "" : "line-clamp-2"}`}>{source.excerpt}</div>
        </div>
    );
};

// "Paper title > B. Advanced RAG"  ->  "B. Advanced RAG": the paper's title adds nothing here.
const shortSection = (section) => {
    const parts = section.split(" > ");
    return parts[parts.length - 1];
};

export default SourceCard;