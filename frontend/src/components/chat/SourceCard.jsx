// One excerpt the answer was built from. V and K are its rank in the vector
// and keyword searches ("–" when that search didn't find it); R is the
// reranker's score from 0 to 1 (hidden when reranking is off).
// cited: the answer refers to it; uncited excerpts were retrieved but not used.
// Clicking it opens it (full excerpt, highlighted); clicking again closes it.
const SourceCard = ({ source, active, cited, onClick }) => {
    const ring = active ? "ring-2 ring-accent" : "hover:ring-1 hover:ring-dash";
    const dim = cited || active ? "" : "opacity-60";
    return (
        <button
            type="button"
            id={`source-${source.number}`}
            onClick={onClick}
            aria-expanded={active}
            className={`flex w-full flex-col gap-1.5 rounded-xl bg-surface px-3.5 py-3 text-left shadow-card ${ring} ${dim}`}
        >
            <div className="flex items-center gap-2 font-mono text-[11px] tabular-nums">
                <span className="flex h-[18px] min-w-[18px] items-center justify-center rounded-md bg-accent-soft text-accent">
                    {source.number}
                </span>
                <span className="text-muted">page {source.page}</span>
                {cited && <span className="rounded-full bg-accent-soft px-1.5 text-accent">cited</span>}
                <span className="flex-1" />
                <span className="text-faint">
                    V{source.vector_rank ?? "–"} · K{source.keyword_rank ?? "–"}
                    {source.rerank_score != null && ` · R${source.rerank_score.toFixed(2)}`}
                </span>
            </div>
            {source.section && (
                <div className={`text-xs font-medium text-muted ${active ? "" : "line-clamp-2"}`}>
                    {shortSection(source.section)}
                </div>
            )}
            <div className={`text-xs leading-normal text-faint ${active ? "" : "line-clamp-2"}`}>{source.excerpt}</div>
        </button>
    );
};

// "Paper title > B. Advanced RAG"  ->  "B. Advanced RAG": the paper's title adds nothing here.
const shortSection = (section) => {
    const parts = section.split(" > ");
    return parts[parts.length - 1];
};

export default SourceCard;