export const getErrorMessage = (error) => {
    if (error.response?.data?.message) {
        return error.response.data.message;
    }
    if (error.response) {
        return `Request failed (${error.response.status})`;
    }
    // No response at all: the server is down, or the browser blocked the request.
    return "Could not reach the server";
};