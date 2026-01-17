// A little key hint, like "U" or "↵".
const TONES = {
    plain: "bg-chip text-faint",
    button: "bg-btn-ink/15",
    accent: "bg-on-accent/20",
};

const Keycap = ({ children, tone = "plain" }) => {
    return (
        <span className={`flex h-[22px] min-w-[22px] items-center justify-center rounded-md px-1 font-mono text-[11px] ${TONES[tone]}`}>
            {children}
        </span>
    );
};

export default Keycap;