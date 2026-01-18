import SourceCard from "./SourceCard";

const SourcesPanel = ({ sources, activeSource }) => {
    return (
        <aside className="flex w-full shrink-0 flex-col gap-2.5 overflow-y-auto bg-page px-5 py-6 shadow-[-1px_0_0_var(--line)] lg:w-80">
            <div className="flex items-baseline justify-between px-1 pb-1">
                <h2 className="text-[13px] font-semibold">Sources</h2>
                <span className="font-mono text-[11px] text-faint">V vector · K keyword rank</span>
            </div>
            {sources.length === 0 && (
                <p className="px-1 text-xs text-faint">The excerpts behind each answer show up here.</p>
            )}
            {sources.map((source) => (
                <SourceCard key={source.number} source={source} active={source.number === activeSource} />
            ))}
        </aside>
    );
};

export default SourcesPanel;