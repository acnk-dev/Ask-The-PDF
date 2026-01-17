import { useEffect, useState } from "react";
import { THEME_KEY } from "../constants/constants";

// Light or dark. index.html sets the starting theme before React loads;
// this hook reads it, and saves every change.
export const useTheme = () => {
    const [theme, setTheme] = useState(document.documentElement.dataset.theme || "light");

    useEffect(() => {
        document.documentElement.dataset.theme = theme;

        localStorage.setItem(THEME_KEY, theme);

    }, [theme]);

    const toggleTheme = () => {
        setTheme(theme === "dark" ? "light" : "dark");
    };

    return { theme, toggleTheme };
};