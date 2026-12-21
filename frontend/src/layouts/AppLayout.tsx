import { useRef, useState } from "react";
import { Outlet } from "react-router-dom";
import { X } from "lucide-react";
import Header from "./Header";
import ChatPanel from "../components/ChatPanel";
import DataHealth from "../components/DataHealth";

function getChatPref(): boolean {
  const value = localStorage.getItem("dacey_open");
  if (value === null) return window.matchMedia("(min-width: 1200px)").matches;
  return value === "1";
}

export default function AppLayout() {
  const [chatOpen, setChatOpen] = useState(getChatPref);
  const chatLauncher = useRef<HTMLButtonElement>(null);
  const toggleChat = () => {
    const next = !chatOpen;
    setChatOpen(next);
    localStorage.setItem("dacey_open", next ? "1" : "0");
  };
  const closeChat = () => {
    toggleChat();
    chatLauncher.current?.focus();
  };

  return (
    <div className="app-shell">
      <Header chatOpen={chatOpen} onToggleChat={toggleChat} chatLauncher={chatLauncher} />
      <div className="app-workspace">
        <main className="app-main">
          <DataHealth />
          <Outlet />
        </main>
        {chatOpen && <button onClick={closeChat} className="chat-close"
          aria-label="Close Dacey" title="Close Dacey" aria-controls="dacey-panel">
          <X size={18} aria-hidden="true" />
        </button>}
        {chatOpen && <aside id="dacey-panel" className="dacey-panel" aria-label="Dacey research assistant"
          onKeyDown={(event) => { if (event.key === "Escape") closeChat(); }}>
          <ChatPanel />
        </aside>}
      </div>
    </div>
  );
}
