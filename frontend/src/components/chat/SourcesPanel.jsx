import SourceCard from "./SourceCard";
import { citedNumbers } from "../../utils/answerFormat";

// The excerpts behind ONE answer: the selected one. Cited excerpts come first.
const SourcesPanel = ({ message, activeSource, onSourceClick }) => {
    const sources = message?.sources ?? [];
    const cited = message?.answer ? citedNumbers(message.answer) : [];

    const citedSources = sources.filter((source) => cited.includes(source.number));
    const otherSources = sources.filter((source) => !cited.includes(source.number));

    return (
        <aside className="flex w-full shrink-0 flex-col gap-2.5 overflow-y-auto bg-page px-5 py-6 shadow-[-1px_0_0_var(--line)] lg:w-80">
            <div className="flex flex-col gap-1 px-1 pb-1">
                <div className="flex items-baseline justify-between">
                    <h2 className="text-[13px] font-semibold">Sources</h2>
                    <span className="font-mono text-[11px] text-faint">V vector · K keyword · R rank</span>
                </div>
                {message && <p className="line-clamp-2 text-xs text-muted">For: {message.question}</p>}
            </div>

            {sources.length === 0 && (
                <p className="px-1 text-xs text-faint">Click an answer to see the excerpts it came from.</p>
            )}
            {citedSources.map((source) => (
                <SourceCard
                    key={source.number}
                    source={source}
                    active={source.number === activeSource}
                    cited
                    onClick={() => onSourceClick(source.number)}
                />
            ))}
            {otherSources.length > 0 && citedSources.length > 0 && (
                <div className="px-1 pt-2 font-mono text-[11px] uppercase tracking-wider text-faint">Also retrieved</div>
            )}
            {otherSources.map((source) => (
                <SourceCard
                    key={source.number}
                    source={source}
                    active={source.number === activeSource}
                    cited={false}
                    onClick={() => onSourceClick(source.number)}
                />
            ))}
        </aside>
    );
};

export default SourcesPanel;