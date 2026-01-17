import { useCallback, useState } from "react";
import apiAxios from "../config/apiAxios";
import { getErrorMessage } from "../utils/apiErrors";

// For requests the user triggers: upload, ask, delete.
// sendRequest(config) returns { body, error }:
//   body  = the response body { code, message, data }, or null if it failed
//   error = the message to show, or null if it worked
// `error` is also kept in state, for showing it after a re-render.
export const useRequest = () => {
    const [loading, setLoading] = useState(false);
    const [error, setError] = useState(null);

    const sendRequest = useCallback(async (config) => {
        setLoading(true);
        setError(null);
        try {
            const response = await apiAxios(config);
            return { body: response.data, error: null };
        } catch (e) {
            const message = getErrorMessage(e);
            setError(message);
            return { body: null, error: message };
        } finally {
            setLoading(false);
        }
    }, []);

    return { loading, error, sendRequest };
};