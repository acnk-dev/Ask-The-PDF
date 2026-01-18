import { Navigate, useOutletContext } from "react-router-dom";

// "/" has nothing of its own: open the newest document, or the upload page if there are none.
const HomePage = () => {
    const { documents, documentsLoading, documentsError, refreshDocuments } = useOutletContext();

    if (documentsError) {
        return (
            <div className="flex flex-1 flex-col items-center justify-center gap-3 p-6 text-center">
                <h1 className="text-lg font-semibold">Can't load your documents</h1>
                <p className="text-sm text-muted">{documentsError}. Is the backend running?</p>
                <button
                    type="button"
                    onClick={() => refreshDocuments()}
                    className="press rounded-full bg-btn px-5 py-2.5 text-sm font-medium text-btn-ink"
                >
                    Try again
                </button>
            </div>
        );
    }
    if (documentsLoading) {
        return null;
    }
    if (documents.length === 0) {
        return <Navigate to="/upload" replace />;
    }
    return <Navigate to={`/documents/${documents[0].id}`} replace />;
};

export default HomePage;