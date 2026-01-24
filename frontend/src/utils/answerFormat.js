// Splits an answer like "uses **Naive RAG** and RAG [2][1]" into pieces the
// page can show: plain text, bold text, and citation numbers.
//
//   [{type: "text", value: "uses "}, {type: "bold", value: "Naive RAG"},
//    {type: "text", value: " and RAG "}, {type: "cite", value: 2}, {type: "cite", value: 1}]

const CITATION = /(\[\d+\])/;
const BOLD = /(\*\*[^*]+\*\*)/;

export const splitAnswer = (answer) => {
    const pieces = [];

    for (const part of answer.split(CITATION)) {
        if (part === "") {
            continue;
        }
        if (CITATION.test(part)) {
            pieces.push({ type: "cite", value: Number(part.slice(1, -1)) });
            continue;
        }
        for (const textPart of part.split(BOLD)) {
            if (textPart === "") {
                continue;
            }
            if (BOLD.test(textPart)) {
                pieces.push({ type: "bold", value: textPart.slice(2, -2) });
            } else {
                pieces.push({ type: "text", value: textPart });
            }
        }
    }
    return pieces;
};

// The source numbers an answer cites, e.g. "...RAG [2][1]" -> [2, 1].
export const citedNumbers = (answer) => {
    const numbers = [];
    for (const piece of splitAnswer(answer)) {
        if (piece.type === "cite" && !numbers.includes(piece.value)) {
            numbers.push(piece.value);
        }
    }
    return numbers;
};