import { useCallback, useEffect, useState } from "react";
import axios from "axios";
import apiAxios from "../config/apiAxios";
import { getErrorMessage } from "../utils/apiErrors";

// For GET requests that load when the component appears: the document list.
// fetchData() can be called again to reload, e.g. after an upload.
export const useFetch = (url) => {
    const [data, setData] = useState(null);
    const [loading, setLoading] = useState(false);
    const [error, setError] = useState(null);

    const fetchData = useCallback(async (signal) => {
        setLoading(true);
        setError(null);
        try {
            const response = await apiAxios({ url: url, signal: signal });
            setData(response.data.data);
        } catch (e) {
            if (!axios.isCancel(e)) {
                setError(getErrorMessage(e));
            }
        } finally {
            setLoading(false);
        }
    }, [url]);

    useEffect(() => {
        const controller = new AbortController();
        fetchData(controller.signal);
        // Cancel the request if the component goes away before it finishes.
        return () => controller.abort();
    }, [fetchData]);

    return { data, loading, error, fetchData };
};