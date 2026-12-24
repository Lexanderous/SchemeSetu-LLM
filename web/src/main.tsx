import "@fontsource-variable/anek-latin";
import "@fontsource-variable/anek-bangla";
import "@fontsource-variable/anek-devanagari";
import "@fontsource-variable/anek-tamil";
import "@fontsource-variable/anek-telugu";
import "./styles.css";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { HashRouter } from "react-router";
import { App } from "./App";
import { I18nProvider } from "./lib/i18n";
import { AppProvider } from "./lib/store";

async function start() {
  await window.SchemeSetuReady; // set only in the static demo, where Python has to start first
  createRoot(document.getElementById("root")!).render(
    <StrictMode>
      <I18nProvider>
        <HashRouter>
          <AppProvider>
            <App />
          </AppProvider>
        </HashRouter>
      </I18nProvider>
    </StrictMode>,
  );
}
void start();
