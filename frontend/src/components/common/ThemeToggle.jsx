import { Moon, Sun } from "lucide-react";

const ThemeToggle = ({ theme, onToggle }) => {
    const isDark = theme === "dark";
    return (
        <button
            type="button"
            onClick={onToggle}
            aria-label={isDark ? "Switch to light theme" : "Switch to dark theme"}
            className="press flex h-8 items-center gap-1.5 rounded-full bg-surface px-3 text-xs text-muted shadow-card"
        >
            {isDark ? <Sun size={14} /> : <Moon size={14} />}
            {isDark ? "Light" : "Dark"}
        </button>
    );
};

export default ThemeToggle;