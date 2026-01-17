import { Link } from "react-router-dom";
import { documentMeta } from "../../utils/format";

const STEPS = ["parse", "chunk", "embed", "store"];

// What came back from the upload: the stored document, and how long each step took.
// A PDF that was already stored comes back with no timings.
const UploadResult = ({ result }) => {
    const { document, seconds } = result.data;
    return (
        <div className="flex flex-col gap-3.5 rounded-2xl bg-surface px-[18px] py-4 shadow-card">
            <div className="flex items-center justify-between gap-3">
                <div className="flex min-w-0 flex-col">
                    <span className="truncate font-medium">{document.filename}</span>
                    <span className="font-mono text-[11px] text-faint">{documentMeta(document)}</span>
                </div>
                <span className="shrink-0 rounded-full bg-accent-soft px-2.5 py-0.5 font-mono text-[11px] text-accent">
                    {result.message}
                </span>
            </div>

            {seconds && (
                <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
                    {STEPS.map((step) => (
                        <div key={step} className="flex flex-col gap-0.5 rounded-[10px] bg-chip px-3 py-2.5">
                            <span className="text-xs font-medium capitalize">{step}</span>
                            <span className="font-mono text-[11px] tabular-nums text-faint">{seconds[step]} s</span>
                        </div>
                    ))}
                </div>
            )}

            <Link
                to={`/documents/${document.id}`}
                className="press flex h-10 w-fit items-center rounded-full bg-accent px-5 text-sm font-medium text-on-accent"
            >
                Ask questions →
            </Link>
        </div>
    );
};

export default UploadResult;