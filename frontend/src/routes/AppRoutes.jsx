import { Navigate, Route, Routes } from "react-router-dom";
import AppLayout from "../components/layout/AppLayout";
import ChatPage from "../pages/ChatPage";
import HomePage from "../pages/HomePage";
import UploadPage from "../pages/UploadPage";

const AppRoutes = () => {
    return (
        <Routes>
            <Route element={<AppLayout />}>
                <Route index element={<HomePage />} />
                <Route path="upload" element={<UploadPage />} />
                <Route path="documents/:documentId" element={<ChatPage />} />
                <Route path="*" element={<Navigate to="/" replace />} />
            </Route>
        </Routes>
    );
};

export default AppRoutes;