import { useRef, useState } from "react";

/** Tabs that work with a keyboard: Tab reaches the row, then the arrow keys move along it. */
export default function Tabs({ tabs }) {
  const [active, setActive] = useState(tabs[0].id);
  const buttons = useRef({});

  function onKeyDown(event) {
    const step = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
    if (!step) return;
    const index = tabs.findIndex((t) => t.id === active);
    const next = tabs[(index + step + tabs.length) % tabs.length].id;
    setActive(next);
    buttons.current[next].focus();
  }

  return (
    <div className="tabs">
      <div role="tablist" aria-label="Match details" onKeyDown={onKeyDown}>
        {tabs.map((t) => (
          <button
            key={t.id}
            ref={(element) => { buttons.current[t.id] = element; }}
            role="tab"
            id={`tab-${t.id}`}
            aria-selected={t.id === active}
            aria-controls="tab-panel"
            tabIndex={t.id === active ? 0 : -1}
            onClick={() => setActive(t.id)}
          >
            {t.label}
          </button>
        ))}
      </div>
      <div role="tabpanel" id="tab-panel" aria-labelledby={`tab-${active}`} tabIndex={0}>
        {tabs.find((t) => t.id === active).content}
      </div>
    </div>
  );
}
