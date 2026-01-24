import { useEffect, useRef } from "react";

// A styled "are you sure?" box, instead of the browser's window.confirm().
// It uses the browser's own <dialog>: Esc closes it, focus stays inside it,
// and the page behind can't be clicked while it's open.
const ConfirmDialog = ({ open, title, message, confirmLabel, danger = false, loading = false, error, onConfirm, onCancel }) => {
    const dialogRef = useRef(null);

    // <dialog> is opened and closed with methods, not a prop, so keep it in step with `open`.
    useEffect(() => {
        const dialog = dialogRef.current;
        if (open && !dialog.open) {
            dialog.showModal();
        }
        if (!open && dialog.open) {
            dialog.close();
        }
    }, [open]);

    // Clicking the dark area outside the box counts as Cancel.
    const handleClick = (event) => {
        if (event.target === dialogRef.current && !loading) {
            onCancel();
        }
    };

    // Esc: the browser fires "cancel"; let React's state decide instead of closing on its own.
    const handleEscape = (event) => {
        event.preventDefault();
        if (!loading) {
            onCancel();
        }
    };

    const confirmColours = danger ? "bg-danger text-on-accent" : "bg-btn text-btn-ink";

    return (
        <dialog
            ref={dialogRef}
            onClick={handleClick}
            onCancel={handleEscape}
            className="m-auto w-[min(420px,calc(100vw-32px))] rounded-[20px] bg-surface p-0 text-ink shadow-card backdrop:bg-black/50 backdrop:backdrop-blur-[2px]"
        >
            <div className="flex flex-col gap-4 p-6">
                <div className="flex flex-col gap-1.5">
                    <h2 className="text-base font-semibold">{title}</h2>
                    <p className="text-sm leading-relaxed text-muted">{message}</p>
                </div>

                {error && <p className="text-sm text-danger">{error}</p>}

                <div className="flex justify-end gap-2">
                    <button
                        type="button"
                        onClick={onCancel}
                        disabled={loading}
                        className="press h-10 rounded-full bg-chip px-5 text-sm font-medium text-ink disabled:opacity-50"
                    >
                        Cancel
                    </button>
                    <button
                        type="button"
                        onClick={onConfirm}
                        disabled={loading}
                        className={`press h-10 rounded-full px-5 text-sm font-medium disabled:opacity-60 ${confirmColours}`}
                    >
                        {loading ? "Working…" : confirmLabel}
                    </button>
                </div>
            </div>
        </dialog>
    );
};

export default ConfirmDialog;