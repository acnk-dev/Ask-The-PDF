import { Link, NavLink } from "react-router-dom";
import { FileText, Plus } from "lucide-react";
import Keycap from "../common/Keycap";
import ThemeToggle from "../common/ThemeToggle";
import { documentMeta } from "../../utils/format";

const Sidebar = ({ documents, documentsError, theme, onToggleTheme }) => {
    return (
        <aside className="flex w-full shrink-0 flex-col gap-5 px-4 py-5 md:w-64">
            <div className="flex items-center gap-2.5 px-1">
                <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-btn text-btn-ink">
                    <FileText size={16} />
                </div>
                <span className="text-[15px] font-semibold tracking-tight">AskThePDF</span>
            </div>

            <Link
                to="/upload"
                className="press flex h-10 items-center justify-between rounded-full bg-btn pl-4 pr-2 font-medium text-btn-ink"
            >
                <span className="flex items-center gap-2">
                    <Plus size={16} />
                    Upload PDF
                </span>
                <Keycap tone="button">U</Keycap>
            </Link>

            <nav className="flex flex-col gap-1" aria-label="Documents">
                <div className="px-2 pb-1.5 font-mono text-[11px] uppercase tracking-wider text-faint">
                    Documents · {documents.length}
                </div>
                {documents.map((document) => (
                    <NavLink key={document.id} to={`/documents/${document.id}`} className={documentLinkClass}>
                        <span className="truncate text-sm font-medium">{document.filename}</span>
                        <span className="font-mono text-[11px] tabular-nums text-faint">{documentMeta(document)}</span>
                    </NavLink>
                ))}
            </nav>

            <div className="flex-1" />

            <div className="flex items-center justify-between gap-2 px-1">
                <span className="flex items-center gap-2 font-mono text-[11px] text-faint">
                    <span className={`h-[7px] w-[7px] rounded-full ${documentsError ? "bg-danger" : "bg-ok"}`} />
                    {documentsError ? "API · unreachable" : "API · connected"}
                </span>
                <ThemeToggle theme={theme} onToggle={onToggleTheme} />
            </div>
        </aside>
    );
};

// NavLink calls this with isActive, so the open document gets the card look.
const documentLinkClass = ({ isActive }) => {
    const base = "flex flex-col gap-0.5 rounded-xl px-3 py-2.5";
    return isActive ? `${base} bg-surface shadow-card` : `${base} hover:bg-surface/60`;
};

export default Sidebar;