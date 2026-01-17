import axios from "axios";

// One axios instance for the whole app. No auth here, so no interceptors.
const apiAxios = axios.create({
    baseURL: import.meta.env.VITE_API_URL,
});

export default apiAxios;