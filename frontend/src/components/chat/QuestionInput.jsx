import { useState } from "react";
import Keycap from "../common/Keycap";

const QuestionInput = ({ onAsk, disabled }) => {
    const [question, setQuestion] = useState("");

    const handleSubmit = (event) => {
        event.preventDefault(); // stop the browser reloading the page
        const trimmed = question.trim();
        if (trimmed === "" || disabled) {
            return;
        }
        onAsk(trimmed);
        setQuestion("");
    };

    return (
        <form onSubmit={handleSubmit} className="flex flex-col gap-2">
            <div className="flex items-center gap-2 rounded-full bg-surface py-1.5 pl-5 pr-1.5 shadow-card">
                <label htmlFor="question" className="sr-only">Question</label>
                <input
                    id="question"
                    value={question}
                    onChange={(event) => setQuestion(event.target.value)}
                    placeholder="Ask something about this PDF"
                    maxLength={1000}
                    autoComplete="off"
                    className="h-10 min-w-0 flex-1 bg-transparent text-[15px] text-ink outline-none placeholder:text-faint"
                />
                <button
                    type="submit"
                    disabled={disabled || question.trim() === ""}
                    className="press flex h-10 items-center gap-2 rounded-full bg-accent pl-4 pr-2 text-sm font-medium text-on-accent disabled:opacity-50"
                >
                    Ask
                    <Keycap tone="accent">↵</Keycap>
                </button>
            </div>
            <span className="pl-5 font-mono text-[11px] text-faint">
                Answers come only from this PDF and cite their excerpts as [n]
            </span>
        </form>
    );
};

export default QuestionInput;