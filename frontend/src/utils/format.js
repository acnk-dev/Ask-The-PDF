// "2026-12-14T01:11:27+05:30"  ->  "14 Dec"
export const formatDate = (isoDate) => {
    return new Date(isoDate).toLocaleDateString("en-GB", { day: "numeric", month: "short" });
};

// "88 pages · 507 chunks"
export const documentMeta = (document) => {
    return `${document.page_count} pages · ${document.chunk_count} chunks`;
};