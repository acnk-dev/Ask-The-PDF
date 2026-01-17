import { useEffect } from "react";
import { Outlet, useNavigate } from "react-router-dom";
import Sidebar from "./Sidebar";
import { useFetch } from "../../hooks/useFetch";
import { useTheme } from "../../hooks/useTheme";

// The frame around every page: sidebar on the left, the page on the right.
// It loads the document list once and hands it to the pages through <Outlet context>.
const AppLayout = () => {
    const { data, loading, error, fetchData } = useFetch("/documents");
    const { theme, toggleTheme } = useTheme();
    const navigate = useNavigate();
    const documents = data?.documents ?? [];

    // Pressing U (outside a text box) opens the upload page.
    useEffect(() => {
        const handleKeyDown = (event) => {
            const typing = ["INPUT", "TEXTAREA"].includes(event.target.tagName);
            if (event.key.toLowerCase() === "u" && !typing && !event.metaKey && !event.ctrlKey) {
                navigate("/upload");
            }
        };
        window.addEventListener("keydown", handleKeyDown);
        return () => window.removeEventListener("keydown", handleKeyDown);
    }, [navigate]);

    const outletContext = {
        documents: documents,
        documentsLoading: loading,
        documentsError: error,
        refreshDocuments: fetchData,
    };

    return (
        <div className="flex min-h-screen flex-col bg-panel md:h-screen md:flex-row">
            <Sidebar documents={documents} documentsError={error} theme={theme} onToggleTheme={toggleTheme} />
            <main className="dot-grid m-2 flex min-h-[600px] min-w-0 flex-1 flex-col overflow-hidden rounded-2xl bg-page shadow-card md:ml-0">
                <Outlet context={outletContext} />
            </main>
        </div>
    );
};

export default AppLayout;