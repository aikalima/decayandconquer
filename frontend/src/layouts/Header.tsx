import { NavLink, Link } from "react-router-dom";
import type { Ref } from "react";
import { MessageSquare, Moon, Sun } from "lucide-react";
import { useTheme } from "../themeContext";
import AiAccess from "../components/AiAccess";

export default function Header({ chatOpen, onToggleChat, chatLauncher }: {
  chatOpen: boolean;
  onToggleChat: () => void;
  chatLauncher: Ref<HTMLButtonElement>;
}) {
  const { theme, setTheme } = useTheme();

  return (
    <header className="app-header">
      <Link to="/" className="app-wordmark" aria-label="Decay And Conquer home">
        Decay <span>/</span> Conquer
      </Link>
      <nav aria-label="Primary" className="top-nav">
        <NavLink to="/app/predictions">Predictions <span>Backtest &amp; forecast</span></NavLink>
        <NavLink to="/app/theta-plays">Theta Plays <span>Premium scanners</span></NavLink>
      </nav>
      <div className="app-header-actions">
        <button ref={chatLauncher} className="chat-launch" onClick={onToggleChat} aria-label="Ask Dacey" title="Ask Dacey"
          aria-expanded={chatOpen} aria-controls="dacey-panel">
          <MessageSquare size={18} aria-hidden="true" />
        </button>
        <AiAccess />
        <div role="group" aria-label="Theme" className="theme-toggle">
          <button type="button" aria-label="Dark mode" title="Graphite Signal - dark mode"
            aria-pressed={theme === "dark"} onClick={() => setTheme("dark")}>
            <Moon size={16} aria-hidden="true" />
          </button>
          <button type="button" aria-label="Light mode" title="Precision Light - light mode"
            aria-pressed={theme === "light"} onClick={() => setTheme("light")}>
            <Sun size={16} aria-hidden="true" />
          </button>
        </div>
      </div>
    </header>
  );
}
