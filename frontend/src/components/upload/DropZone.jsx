import { useRef, useState } from "react";
import { Upload } from "lucide-react";
import { MAX_UPLOAD_MB } from "../../constants/constants";

// Takes a PDF by drag and drop or the file picker, checks it, and passes it to onFile.
const DropZone = ({ onFile, disabled }) => {
    const inputRef = useRef(null);
    const [dragging, setDragging] = useState(false);
    const [problem, setProblem] = useState(null);

    const acceptFile = (file) => {
        if (!file) {
            return;
        }
        if (!file.name.toLowerCase().endsWith(".pdf")) {
            setProblem("Only .pdf files can be uploaded");
            return;
        }
        if (file.size > MAX_UPLOAD_MB * 1024 * 1024) {
            setProblem(`The file is larger than ${MAX_UPLOAD_MB} MB`);
            return;
        }
        setProblem(null);
        onFile(file);
    };

    const handleDrop = (event) => {
        event.preventDefault(); // stop the browser opening the PDF itself
        setDragging(false);
        if (!disabled) {
            acceptFile(event.dataTransfer.files[0]);
        }
    };

    const handleDragOver = (event) => {
        event.preventDefault(); // needed, or the browser won't allow the drop
        setDragging(true);
    };

    const handlePicked = (event) => {
        acceptFile(event.target.files[0]);
        event.target.value = ""; // so picking the same file again still fires onChange
    };

    const outline = dragging ? "outline-accent bg-accent-soft" : "outline-dash";

    return (
        <div className="rounded-[20px] bg-surface p-1.5 shadow-card">
            <div
                onDrop={handleDrop}
                onDragOver={handleDragOver}
                onDragLeave={() => setDragging(false)}
                className={`flex flex-col items-center gap-3 rounded-[14px] px-6 py-10 text-center outline-[1.5px] -outline-offset-[1.5px] outline-dashed ${outline}`}
            >
                <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-chip text-muted">
                    <Upload size={20} />
                </div>
                <div className="text-[15px] font-medium">Drop a PDF here</div>
                <input ref={inputRef} type="file" accept=".pdf,application/pdf" onChange={handlePicked} className="hidden" />
                <button
                    type="button"
                    onClick={() => inputRef.current.click()}
                    disabled={disabled}
                    className="press h-10 rounded-full bg-btn px-5 text-sm font-medium text-btn-ink disabled:opacity-50"
                >
                    Choose file
                </button>
                <span className="font-mono text-[11px] text-faint">
                    .pdf · up to {MAX_UPLOAD_MB} MB · text PDFs (scans not supported yet)
                </span>
                {problem && <span className="text-sm text-danger">{problem}</span>}
            </div>
        </div>
    );
};

export default DropZone;