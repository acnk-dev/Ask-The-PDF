import { useState } from "react";
import { useOutletContext } from "react-router-dom";
import DropZone from "../components/upload/DropZone";
import UploadResult from "../components/upload/UploadResult";
import { useRequest } from "../hooks/useRequest";

const UploadPage = () => {
    const { refreshDocuments } = useOutletContext();
    const { loading, error, sendRequest } = useRequest();
    const [fileName, setFileName] = useState(null);
    const [result, setResult] = useState(null);

    const uploadFile = async (file) => {
        setFileName(file.name);
        setResult(null);

        const formData = new FormData();
        formData.append("file", file); // "file" is the parameter name in upload_document()

        const { body } = await sendRequest({ url: "/documents", method: "post", data: formData });
        if (body) {
            setResult(body);
            refreshDocuments(); // so the new PDF shows up in the sidebar
        }
    };

    return (
        <div className="flex flex-1 justify-center overflow-y-auto px-6 py-16">
            <div className="flex w-full max-w-xl flex-col gap-6">
                <div className="flex flex-col gap-1.5">
                    <h1 className="text-[28px] font-semibold tracking-tight">Add a PDF</h1>
                    <p className="text-muted">
                        It's parsed, split into chunks and embedded once. After that, questions take about a second.
                    </p>
                </div>

                <DropZone onFile={uploadFile} disabled={loading} />

                {loading && (
                    <div className="flex flex-col gap-3 rounded-2xl bg-surface px-[18px] py-4 shadow-card">
                        <div className="flex items-center justify-between gap-3">
                            <span className="truncate font-medium">{fileName}</span>
                            <span className="shrink-0 rounded-full bg-accent-soft px-2.5 py-0.5 font-mono text-[11px] text-accent">
                                Processing…
                            </span>
                        </div>
                        <div className="h-1.5 overflow-hidden rounded-full bg-chip">
                            <div className="h-full w-full animate-pulse rounded-full bg-accent/60" />
                        </div>
                        <span className="font-mono text-[11px] text-faint">
                            Parsing, chunking and embedding. Large PDFs can take 20–30 seconds.
                        </span>
                    </div>
                )}

                {error && !loading && (
                    <div className="rounded-2xl bg-surface px-[18px] py-4 text-sm text-danger shadow-card">
                        {fileName}: {error}
                    </div>
                )}

                {result && <UploadResult result={result} />}

                <span className="font-mono text-[11px] text-faint">
                    Uploading the same PDF twice returns the stored copy instantly.
                </span>
            </div>
        </div>
    );
};

export default UploadPage;