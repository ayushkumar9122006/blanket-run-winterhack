import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import { initBack } from "./useBack";
import "./fonts.css";
import "./styles.css";

initBack();
createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
